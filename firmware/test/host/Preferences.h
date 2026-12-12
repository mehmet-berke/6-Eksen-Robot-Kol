// Masaüstü test düzeneği: ESP32 Preferences (NVS) yerine bellekte sözlük.
// SIM_NVS ortam değişkeni verilirse değerler o dosyada tutulur: böylece güç kesintisi
// (süreci öldürüp yeniden başlatmak) testlerde taklit edilebilir.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>

class Preferences {
 public:
  bool begin(const char*, bool = false) {
    const char* f = getenv("SIM_NVS");
    path_ = f ? f : "";
    load();
    return true;
  }
  size_t putBytes(const char* key, const void* v, size_t n) {
    blob_[key] = std::string((const char*)v, n);
    save();
    return n;
  }
  size_t getBytes(const char* key, void* out, size_t n) {
    auto it = blob_.find(key);
    if (it == blob_.end() || it->second.size() != n) return 0;
    memcpy(out, it->second.data(), n);
    return n;
  }
  size_t putBool(const char* key, bool v) { num_[key] = v ? 1 : 0; save(); return 1; }
  bool getBool(const char* key, bool def = false) {
    auto it = num_.find(key);
    return it == num_.end() ? def : it->second != 0;
  }

 private:
  std::string path_;
  std::map<std::string, std::string> blob_;
  std::map<std::string, int> num_;

  void load() {
    blob_.clear(); num_.clear();
    if (path_.empty()) return;
    FILE* f = fopen(path_.c_str(), "rb");
    if (!f) return;
    char key[32]; int kind, n;
    while (fscanf(f, "%31s %d %d", key, &kind, &n) == 3) {
      if (kind == 0) { num_[key] = n; continue; }
      std::string v(n, '\0');
      fgetc(f);                                  // ayıraç boşluk
      if (fread(&v[0], 1, n, f) != (size_t)n) break;
      blob_[key] = v;
    }
    fclose(f);
  }
  void save() {
    if (path_.empty()) return;
    FILE* f = fopen(path_.c_str(), "wb");
    if (!f) return;
    for (auto& kv : num_) fprintf(f, "%s 0 %d\n", kv.first.c_str(), kv.second);
    for (auto& kv : blob_) {
      fprintf(f, "%s 1 %d ", kv.first.c_str(), (int)kv.second.size());
      fwrite(kv.second.data(), 1, kv.second.size(), f);
      fputc('\n', f);
    }
    fclose(f);
  }
};
