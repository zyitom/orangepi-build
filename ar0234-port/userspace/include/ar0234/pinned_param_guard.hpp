// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <filesystem>
#include <vector>

namespace ar0234 {

/// Exception-safe snapshot of a parameter file for the experimental WB
/// warmup bake (NEXT-TASKS N8).
///
/// The constructor reads the original bytes and permissions, fails loudly
/// if the file cannot be read, and writes a safety copy (.pinbak.<pid>, same
/// directory, same permissions) right away -- before anything is pinned, so
/// a mid-bake crash or restore failure can never lose the original bytes.
/// restore() renames the safety copy back atomically, re-reads the file and
/// compares byte for byte; only a verified match counts as restored. The
/// destructor restores unless restore() already ran, so an exception between
/// pinning and restore cannot leave the file pinned. If the restore itself
/// fails, keeper() names the surviving copy of the original bytes and the
/// failure is reported on stderr.
class PinnedParamGuard {
public:
	explicit PinnedParamGuard(std::filesystem::path file);
	PinnedParamGuard(const PinnedParamGuard &) = delete;
	PinnedParamGuard &operator=(const PinnedParamGuard &) = delete;
	~PinnedParamGuard();

	/// True only when the file was verified identical to the original
	/// (or restore already succeeded earlier). False on any failure;
	/// keeper() then names the surviving copy of the original bytes.
	[[nodiscard]] bool restore();

	[[nodiscard]] const std::filesystem::path &keeper() const noexcept
	{
		return keeper_;
	}

private:
	std::filesystem::path file_;
	std::filesystem::path keeper_; // unique temp in the same directory
	std::vector<char> original_;
	std::filesystem::perms perms_{};
	bool restored_ = false;
};

} // namespace ar0234
