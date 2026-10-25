// SPDX-License-Identifier: GPL-2.0-or-later
//
// Host-side unit test for the /etc/ar0234.conf parser (run: make hosttest).
// The N8 WB bake in apps/ar0234-3ad.cpp keys off conf.wb_temperature(), so
// the parsing of awb/wb_temperature/mode combinations is worth a real test
// instead of eyeballing.
#include "ar0234/ar0234conf.hpp"

#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <string>

namespace fs = std::filesystem;

static int failures;

static void check(bool ok, const char *what)
{
	if (!ok) {
		std::fprintf(stderr, "FAIL: %s\n", what);
		failures++;
	}
}

static fs::path write_conf(const std::string &body)
{
	static int n;
	auto p = fs::temp_directory_path() /
		 ("ar0234conf-test-" + std::to_string(++n) + ".conf");
	std::ofstream{p} << body;
	return p;
}

static bool warns_about(const ar0234::Ar0234Conf &c, const char *needle)
{
	for (const auto &w : c.warnings())
		if (w.find(needle) != std::string::npos)
			return true;
	return false;
}

int main()
{
	{ // the N8 happy path: fixed mode + pinned colour temperature
		auto p = write_conf("mode=fixed\nawb=fixed\nwb_temperature=5000\n");
		auto c = ar0234::Ar0234Conf::load(p);
		check(c.present(), "present");
		check(c.fixed(), "mode=fixed");
		check(c.wb_temperature() && *c.wb_temperature() == 5000,
		      "wb_temperature=5000");
		check(c.warnings().empty(), "no warnings");
		fs::remove(p);
	}
	{ // auto mode + awb=fixed: parsed, but 3ad refuses to apply it (N8)
		auto p = write_conf("mode=auto\nawb=fixed\nwb_temperature=5000\n");
		auto c = ar0234::Ar0234Conf::load(p);
		check(!c.fixed(), "mode=auto");
		check(c.wb_temperature() && *c.wb_temperature() == 5000,
		      "auto mode still parses the pin");
		fs::remove(p);
	}
	{ // awb=fixed without a temperature is a warning, not a pin
		auto p = write_conf("mode=fixed\nawb=fixed\n");
		auto c = ar0234::Ar0234Conf::load(p);
		check(!c.wb_temperature(), "no pin without wb_temperature");
		check(warns_about(c, "awb=fixed without wb_temperature"),
		      "warning for pinless awb=fixed");
		fs::remove(p);
	}
	{ // junk values are rejected with a warning, never a pin
		auto p = write_conf("mode=fixed\nawb=fixed\nwb_temperature=0\n");
		auto c = ar0234::Ar0234Conf::load(p);
		check(!c.wb_temperature(), "wb_temperature=0 rejected");
		check(warns_about(c, "wb_temperature wants a positive"),
		      "warning for wb_temperature=0");
		fs::remove(p);
	}
	{ // a missing file keeps the documented auto default
		auto c = ar0234::Ar0234Conf::load(
			"/nonexistent/ar0234.conf-should-not-exist");
		check(!c.present(), "missing file not present");
		check(!c.fixed() && !c.wb_temperature(), "missing file = auto");
	}

	if (failures) {
		std::fprintf(stderr, "%d failure(s)\n", failures);
		return 1;
	}
	std::puts("conf host test: all passed");
	return 0;
}
