#pragma once

#include <cstdint>
#include <string>

namespace agentd {

struct HttpResponse {
    bool        ok        = false;
    long        http_code = 0;
    std::string body;
    std::string error;
};

struct HardwareHashes {
    std::string hash_mb;
    std::string hash_cpu;
    std::string hash_ssd;
};

// RAII libcurl HTTP/HTTPS JSON client.
class HttpClient {
public:
    HttpClient();
    ~HttpClient();

    HttpClient(const HttpClient&) = delete;
    HttpClient& operator=(const HttpClient&) = delete;

    HttpResponse get(const std::string& url);
    HttpResponse post_json(const std::string& url, const std::string& json_body);
    HttpResponse patch_json(const std::string& url, const std::string& json_body);

private:
    HttpResponse perform(const char* method,
                         const std::string& url,
                         const std::string* json_body);

    void* curl_ = nullptr;  // CURL* opaque handle to keep header clean.
};

// Computes SHA-256 hex digest using OpenSSL EVP_Digest().
std::string sha256_hex(const std::string& data);

// Computes HMAC-SHA256 hex digest using OpenSSL HMAC().
std::string hmac_sha256_hex(const std::string& key, const std::string& data);

// Derives stable Linux hardware hashes (DMI / /etc/machine-id / /proc/cpuinfo / root dev).
HardwareHashes compute_hardware_hashes();

// Host identity helpers for registration payload.
std::string get_hostname_str();
std::string get_local_ip_str();
std::string get_os_version_str();

// Persist and reload agent_id with 0600 file permissions.
std::string load_agent_id(const std::string& path);
bool        save_agent_id(const std::string& path, const std::string& agent_id);

// Stage-3 UDP C2_AUTH discovery listener (port 9999, 30s replay window,
// OpenSSL HMAC-SHA256 + constant-time CRYPTO_memcmp verification).
// Returns "http://<ip>:8000" on success, or empty string on timeout/failure.
std::string discover_c2_server(const std::string& secret, int port, int timeout_ms);

}  // namespace agentd
