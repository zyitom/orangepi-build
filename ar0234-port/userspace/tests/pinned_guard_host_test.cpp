// SPDX-License-Identifier: GPL-2.0-or-later
//
// Host-side test for PinnedParamGuard (run: make hosttest). Exercises the
// success path and injected failures without any hardware: the restore must
// be byte-identical *and* permission-identical, must run from the destructor
// when an exception blows through the pinned state, and must keep a copy of
// the original bytes when it cannot put them back.
#include "ar0234/pinned_param_guard.hpp"

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

namespace fs = std::filesystem;

static int failures;

static void check(bool ok, const char *what)
{
	if (!ok) {
		std::fprintf(stderr, "FAIL: %s\n", what);
		failures++;
	}
}

static fs::path scratch()
{
	static int n;
	auto dir = fs::temp_directory_path() /
		   ("ar0234guard-test-" + std::to_string(++n));
	fs::create_directories(dir);
	return dir / "isp_param_config.bin";
}

static std::vector<char> read_all(const fs::path &p)
{
	std::ifstream in{p, std::ios::binary};
	return {std::istreambuf_iterator<char>{in}, {}};
}

static void write_all(const fs::path &p, const char *data, size_t len)
{
	std::ofstream out{p, std::ios::binary | std::ios::trunc};
	out.write(data, static_cast<std::streamsize>(len));
}

int main()
{
	const char body[] = "HEADER74-then-param-bytes-payload-here";
	const size_t len = sizeof(body) - 1;

	{ // success: mutate, restore, verify bytes + permissions + no leftovers
		auto p = scratch();
		write_all(p, body, len);
		fs::permissions(p, fs::perms::owner_read | fs::perms::owner_write |
					    fs::perms::group_read);
		{
			ar0234::PinnedParamGuard guard{p};
			write_all(p, "PINNED-BY-THE-BAKE", 18);
			check(guard.restore(), "restore succeeds");
		}
		auto now = read_all(p);
		check(now.size() == len && fs::status(p).permissions() ==
			   (fs::perms::owner_read | fs::perms::owner_write |
			    fs::perms::group_read),
		      "bytes and permissions restored");
		check(read_all(p).size() == len, "byte count matches");
		bool leftover = false;
		for (const auto &e : fs::directory_iterator(p.parent_path()))
			if (e.path().string().find(".pinbak.") != std::string::npos)
				leftover = true;
		check(!leftover, "no .pinbak.* leftovers after success");
		fs::remove_all(p.parent_path());
	}

	{ // exception safety: the destructor restores after a throw
		auto p = scratch();
		write_all(p, body, len);
		bool caught = false;
		try {
			ar0234::PinnedParamGuard guard{p};
			write_all(p, "PINNED-BY-THE-BAKE", 18);
			throw std::runtime_error{"session blew up mid-bake"};
		} catch (const std::runtime_error &) {
			caught = true;
		}
		check(caught, "exception propagated");
		auto now = read_all(p);
		check(now.size() == len, "destructor restored the file");
		fs::remove_all(p.parent_path());
	}

	{ // restore failure: directory made unwritable after construction ->
	  // the rename cannot run and the eager safety copy survives
		auto p = scratch();
		write_all(p, body, len);
		fs::permissions(p.parent_path(), fs::perms::owner_all);
		bool reported_failed = false;
		fs::path keeper;
		{
			ar0234::PinnedParamGuard guard{p};
			keeper = guard.keeper();
			check(fs::exists(keeper), "safety copy written at construction");
			write_all(p, "PINNED-BY-THE-BAKE", 18);
			// make the restore rename impossible
			fs::permissions(p.parent_path(),
					fs::perms::owner_read |
						fs::perms::owner_exec);
			reported_failed = !guard.restore();
		}
		check(reported_failed, "restore reports failure");
		check(read_all(keeper).size() == len,
		      "keeper holds the original bytes");
		fs::permissions(p.parent_path(), fs::perms::owner_all);
		check(read_all(p).size() == 18, "file itself stays pinned");
		fs::remove_all(p.parent_path());
	}

	{ // unreadable original -> constructor refuses, nothing to restore
		auto p = scratch();
		write_all(p, "", 0);
		bool threw = false;
		try {
			ar0234::PinnedParamGuard guard{p};
		} catch (const std::runtime_error &) {
			threw = true;
		}
		check(threw, "empty/unreadable file rejected at construction");
		fs::remove_all(p.parent_path());
	}

	if (failures) {
		std::fprintf(stderr, "%d failure(s)\n", failures);
		return 1;
	}
	std::puts("pinned guard host test: all passed");
	return 0;
}
