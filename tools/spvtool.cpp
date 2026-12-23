// spvtool: offline SPIR-V helper for translated programs (tools/progcache.py extract output).
//   spvtool dis <in.spv> <out.txt>          disassemble (friendly names, one instruction a line)
//   spvtool as  <in.txt> <out.spv>          assemble what `dis` wrote (after an edit by hand)
//   spvtool opt <in.spv> <out.spv> [perf|size]   run SPIRV-Tools' performance (default) or size passes
//   spvtool val <in.spv>                    validate (Vulkan 1.3)
// Built by tools/build_spvtool.cmd against the SPIRV-Tools libraries of Kyty's build tree.
#include "spirv-tools/libspirv.hpp"
#include "spirv-tools/optimizer.hpp"

#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

namespace {

bool ReadWords(const char* path, std::vector<uint32_t>* words) {
	std::ifstream f(path, std::ios::binary);
	if (!f) {
		std::fprintf(stderr, "cannot open %s\n", path);
		return false;
	}
	std::vector<char> bytes((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
	if (bytes.size() % 4 != 0) {
		std::fprintf(stderr, "%s: size not a multiple of 4\n", path);
		return false;
	}
	words->resize(bytes.size() / 4);
	std::memcpy(words->data(), bytes.data(), bytes.size());
	return true;
}

void Consumer(spv_message_level_t, const char*, const spv_position_t& pos, const char* msg) {
	std::fprintf(stderr, "spirv-tools: %zu: %s\n", pos.index, msg);
}

}  // namespace

int main(int argc, char** argv) {
	if (argc < 3) {
		std::fprintf(stderr, "usage: spvtool dis|opt|val <in.spv> [out] [perf|size]\n");
		return 2;
	}
	std::vector<uint32_t> words;
	const std::string mode = argv[1];
	if (mode == "as" && argc > 3) {
		std::ifstream in(argv[2], std::ios::binary);
		const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
		spvtools::SpirvTools tools(SPV_ENV_UNIVERSAL_1_3); // the version the recompiler writes
		tools.SetMessageConsumer(Consumer);
		if (!tools.Assemble(text, &words)) {
			return 1;
		}
		std::ofstream out(argv[3], std::ios::binary);
		out.write(reinterpret_cast<const char*>(words.data()), static_cast<std::streamsize>(words.size() * 4));
		return 0;
	}
	if (!ReadWords(argv[2], &words)) {
		return 1;
	}
	if (mode == "dis") {
		spvtools::SpirvTools tools(SPV_ENV_VULKAN_1_3);
		tools.SetMessageConsumer(Consumer);
		std::string text;
		if (!tools.Disassemble(words, &text,
		                       SPV_BINARY_TO_TEXT_OPTION_NO_HEADER | SPV_BINARY_TO_TEXT_OPTION_FRIENDLY_NAMES)) {
			return 1;
		}
		if (argc > 3) {
			std::ofstream out(argv[3], std::ios::binary);
			out << text;
		} else {
			std::cout << text;
		}
		return 0;
	}
	if (mode == "val") {
		spvtools::SpirvTools tools(SPV_ENV_VULKAN_1_3);
		tools.SetMessageConsumer(Consumer);
		spvtools::ValidatorOptions options;
		options.SetUniformBufferStandardLayout(true);
		const bool ok = tools.Validate(words.data(), words.size(), options);
		std::printf("%s\n", ok ? "valid" : "INVALID");
		return ok ? 0 : 1;
	}
	if (mode == "opt" && argc > 3) {
		spvtools::Optimizer opt(SPV_ENV_VULKAN_1_3);
		opt.SetMessageConsumer(Consumer);
		if (argc > 4 && std::strcmp(argv[4], "size") == 0) {
			opt.RegisterSizePasses();
		} else {
			opt.RegisterPerformancePasses();
		}
		std::vector<uint32_t> result;
		spvtools::ValidatorOptions vopts;
		spvtools::OptimizerOptions oopts;
		oopts.set_run_validator(false);
		if (!opt.Run(words.data(), words.size(), &result, oopts)) {
			std::fprintf(stderr, "optimizer failed\n");
			return 1;
		}
		std::ofstream out(argv[3], std::ios::binary);
		out.write(reinterpret_cast<const char*>(result.data()), static_cast<std::streamsize>(result.size() * 4));
		std::printf("%zu -> %zu words\n", words.size(), result.size());
		return 0;
	}
	std::fprintf(stderr, "unknown mode %s\n", argv[1]);
	return 2;
}
