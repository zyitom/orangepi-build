// SPDX-License-Identifier: GPL-2.0-or-later
#include "ar0234/pinned_param_guard.hpp"

#include <cstdio>
#include <fstream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <system_error>

#include <unistd.h>

namespace ar0234 {
namespace fs = std::filesystem;

PinnedParamGuard::PinnedParamGuard(fs::path file)
	: file_{std::move(file)}, keeper_{file_}
{
	/* not `keeper_{file_ += ...}` in the member-init list: += mutates
	 * file_ itself and both paths would end up pointing at the temp */
	keeper_ += ".pinbak." + std::to_string(::getpid());
	std::ifstream in{file_, std::ios::binary};
	original_.assign(std::istreambuf_iterator<char>{in}, {});
	if (original_.empty())
		throw std::runtime_error{"cannot read " + file_.string()};
	std::error_code ec;
	perms_ = fs::status(file_, ec).permissions();
	if (ec)
		throw std::runtime_error{"cannot stat " + file_.string() + ": " +
					 ec.message()};
	/* Write the safety copy eagerly, before anything is pinned: if this
	 * fails nothing has been changed yet, so throwing is safe; if a later
	 * restore fails (or the process dies mid-bake) the original bytes are
	 * already on disk next to the file. */
	{
		std::ofstream out{keeper_, std::ios::binary | std::ios::trunc};
		out.write(original_.data(),
			  static_cast<std::streamsize>(original_.size()));
		out.flush();
		if (!out)
			throw std::runtime_error{"cannot write " + keeper_.string()};
	}
	fs::permissions(keeper_, perms_, ec);
	if (ec)
		throw std::runtime_error{"cannot chmod " + keeper_.string() + ": " +
					 ec.message()};
}

bool PinnedParamGuard::restore()
{
	if (restored_)
		return true;
	restored_ = true; // exactly one attempt, whether called or thrown into
	bool ok = true;
	try {
		std::error_code ec;
		fs::rename(keeper_, file_, ec);
		if (ec)
			ok = false;
		if (ok) {
			// only a byte-identical file counts as restored
			std::ifstream in{file_, std::ios::binary};
			std::vector<char> now{std::istreambuf_iterator<char>{in}, {}};
			ok = now == original_;
		}
	} catch (...) {
		ok = false;
	}
	if (!ok)
		std::fprintf(stderr,
			     "ar0234-3ad: parameter file restore FAILED; the "
			     "original bytes are kept at %s\n",
			     keeper_.string().c_str());
	return ok;
}

PinnedParamGuard::~PinnedParamGuard()
{
	(void)restore();
}

} // namespace ar0234
