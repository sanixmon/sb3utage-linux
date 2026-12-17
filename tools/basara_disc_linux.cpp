// basara_disc_linux.cpp - UTF-8 C ABI wrapper over runtime/disc/disc_extract.cpp for Linux tools.
#include "../runtime/disc/disc_extract.h"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <memory>
#include <string>
#include <unordered_map>

namespace {

struct OpenGame {
    std::unique_ptr<disc::GameDisc> disc;
    std::unordered_map<std::string, const disc::DiscFile*> files;
};

void CopyMsg(const std::string& text, char* out, int size) {
    if (!out || size <= 0) return;
    const size_t n = std::min(text.size(), static_cast<size_t>(size - 1));
    std::memcpy(out, text.data(), n);
    out[n] = '\0';
}

}  // namespace

extern "C" {

__attribute__((visibility("default")))
int bd_read_header(const char* path, uint8_t* header, char* message, int messageSize) {
    try {
        const disc::ReadAt read = disc::OpenFile(std::filesystem::path(path));
        if (!read) {
            CopyMsg("Couldn't open the game file.", message, messageSize);
            return 0;
        }
        std::string why;
        if (!disc::ReadHeader(read, header, why)) {
            CopyMsg(why, message, messageSize);
            return 0;
        }
        return 1;
    } catch (const std::exception& e) {
        CopyMsg(e.what(), message, messageSize);
        return 0;
    }
}

__attribute__((visibility("default")))
void* bd_open(const char* path, char* message, int messageSize) {
    try {
        disc::ReadAt read = disc::OpenFile(std::filesystem::path(path));
        if (!read) {
            CopyMsg("Couldn't open the game file.", message, messageSize);
            return nullptr;
        }
        std::string why;
        auto game = std::make_unique<OpenGame>();
        game->disc = disc::GameDisc::Open(std::move(read), why);
        if (!game->disc) {
            CopyMsg(why, message, messageSize);
            return nullptr;
        }
        for (const disc::DiscFile& file : game->disc->Files()) {
            game->files.emplace(file.path, &file);
        }
        return game.release();
    } catch (const std::exception& e) {
        CopyMsg(e.what(), message, messageSize);
        return nullptr;
    }
}

__attribute__((visibility("default")))
int64_t bd_file_size(void* handle, const char* path) {
    const auto* game = static_cast<OpenGame*>(handle);
    const auto found = game->files.find(path);
    return found == game->files.end() ? -1 : static_cast<int64_t>(found->second->size);
}

__attribute__((visibility("default")))
int bd_read_file(void* handle, const char* path, uint8_t* out, int64_t size, char* message, int messageSize) {
    auto* game = static_cast<OpenGame*>(handle);
    const auto found = game->files.find(path);
    if (found == game->files.end() || static_cast<uint64_t>(size) != found->second->size) {
        CopyMsg(std::string(path) + ": not on the disc", message, messageSize);
        return 0;
    }
    if (size == 0) return 1;
    std::string error;
    if (!game->disc->Read(found->second->offset, out, static_cast<size_t>(size), &error)) {
        CopyMsg(std::string(path) + ": " + error, message, messageSize);
        return 0;
    }
    return 1;
}

__attribute__((visibility("default")))
void bd_close(void* handle) {
    delete static_cast<OpenGame*>(handle);
}

}  // extern "C"
