#include "http_client.hpp"

#include <arpa/inet.h>
#include <cerrno>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <curl/curl.h>
#include <fcntl.h>
#include <fstream>
#include <iomanip>
#include <netinet/in.h>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/hmac.h>
#include <poll.h>
#include <sstream>
#include <sys/socket.h>
#include <sys/utsname.h>
#include <unistd.h>

#include "logger.hpp"

namespace agentd {

namespace {

std::size_t write_callback(char* ptr, std::size_t size, std::size_t nmemb, void* userdata) {
    auto* buf = static_cast<std::string*>(userdata);
    std::size_t total = size * nmemb;
    buf->append(ptr, total);
    return total;
}

std::string to_hex(const unsigned char* data, unsigned int len) {
    std::ostringstream oss;
    oss << std::hex << std::setfill('0');
    for (unsigned int i = 0; i < len; ++i) {
        oss << std::setw(2) << static_cast<int>(data[i]);
    }
    return oss.str();
}

std::string read_first_line(const char* path) {
    std::ifstream file(path);
    if (!file.is_open()) {
        return "";
    }
    std::string line;
    if (!std::getline(file, line)) {
        return "";
    }
    while (!line.empty() && (line.back() == '\r' || line.back() == '\n' || line.back() == ' ')) {
        line.pop_back();
    }
    return line;
}

std::string read_cpu_fingerprint() {
    std::ifstream file("/proc/cpuinfo");
    if (!file.is_open()) {
        return "";
    }
    std::string vendor;
    std::string model;
    std::string cores;
    std::string line;
    while (std::getline(file, line)) {
        if (vendor.empty() && line.rfind("vendor_id", 0) == 0) {
            auto pos = line.find(':');
            if (pos != std::string::npos) vendor = line.substr(pos + 1);
        } else if (model.empty() && line.rfind("model name", 0) == 0) {
            auto pos = line.find(':');
            if (pos != std::string::npos) model = line.substr(pos + 1);
        } else if (cores.empty() && line.rfind("cpu cores", 0) == 0) {
            auto pos = line.find(':');
            if (pos != std::string::npos) cores = line.substr(pos + 1);
        }
        if (!vendor.empty() && !model.empty() && !cores.empty()) {
            break;
        }
    }
    return vendor + "|" + model + "|" + cores;
}

std::string read_root_block_device() {
    std::ifstream mounts("/proc/mounts");
    if (!mounts.is_open()) {
        return "";
    }
    std::string dev;
    std::string mnt;
    std::string rest;
    while (mounts >> dev >> mnt) {
        std::getline(mounts, rest);
        if (mnt == "/") {
            return dev;
        }
    }
    return "";
}

bool ensure_curl_global() {
    static bool initialized = false;
    if (!initialized) {
        CURLcode rc = curl_global_init(CURL_GLOBAL_DEFAULT);
        if (rc != CURLE_OK) {
            log::error("http", std::string("curl_global_init failed: ") + curl_easy_strerror(rc));
            return false;
        }
        initialized = true;
    }
    return true;
}

}  // namespace

HttpClient::HttpClient() {
    if (ensure_curl_global()) {
        curl_ = curl_easy_init();
    }
}

HttpClient::~HttpClient() {
    if (curl_ != nullptr) {
        curl_easy_cleanup(static_cast<CURL*>(curl_));
        curl_ = nullptr;
    }
}

HttpResponse HttpClient::perform(const char* method,
                                 const std::string& url,
                                 const std::string* json_body) {
    HttpResponse resp;
    if (curl_ == nullptr) {
        resp.error = "libcurl handle not initialized";
        return resp;
    }

    CURL* handle = static_cast<CURL*>(curl_);
    curl_easy_reset(handle);

    curl_easy_setopt(handle, CURLOPT_URL, url.c_str());
    curl_easy_setopt(handle, CURLOPT_CUSTOMREQUEST, method);
    curl_easy_setopt(handle, CURLOPT_WRITEFUNCTION, write_callback);
    curl_easy_setopt(handle, CURLOPT_WRITEDATA, &resp.body);
    curl_easy_setopt(handle, CURLOPT_CONNECTTIMEOUT, 5L);
    curl_easy_setopt(handle, CURLOPT_TIMEOUT, 10L);
    curl_easy_setopt(handle, CURLOPT_NOSIGNAL, 1L);

    struct curl_slist* headers = nullptr;
    if (json_body != nullptr) {
        headers = curl_slist_append(headers, "Content-Type: application/json");
        headers = curl_slist_append(headers, "Accept: application/json");
        curl_easy_setopt(handle, CURLOPT_HTTPHEADER, headers);
        curl_easy_setopt(handle, CURLOPT_POSTFIELDS, json_body->c_str());
        curl_easy_setopt(handle, CURLOPT_POSTFIELDSIZE, static_cast<long>(json_body->size()));
    } else {
        headers = curl_slist_append(headers, "Accept: application/json");
        curl_easy_setopt(handle, CURLOPT_HTTPHEADER, headers);
    }

    CURLcode rc = curl_easy_perform(handle);
    if (headers != nullptr) {
        curl_slist_free_all(headers);
    }

    if (rc != CURLE_OK) {
        resp.error = curl_easy_strerror(rc);
        return resp;
    }

    curl_easy_getinfo(handle, CURLINFO_RESPONSE_CODE, &resp.http_code);
    resp.ok = (resp.http_code >= 200 && resp.http_code < 300);
    return resp;
}

HttpResponse HttpClient::get(const std::string& url) {
    return perform("GET", url, nullptr);
}

HttpResponse HttpClient::post_json(const std::string& url, const std::string& json_body) {
    return perform("POST", url, &json_body);
}

HttpResponse HttpClient::patch_json(const std::string& url, const std::string& json_body) {
    return perform("PATCH", url, &json_body);
}

std::string sha256_hex(const std::string& data) {
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int  digest_len = 0;
    if (EVP_Digest(data.data(), data.size(), digest, &digest_len, EVP_sha256(), nullptr) != 1) {
        return "";
    }
    return to_hex(digest, digest_len);
}

std::string hmac_sha256_hex(const std::string& key, const std::string& data) {
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int  digest_len = 0;
    unsigned char* res = HMAC(EVP_sha256(),
                              key.data(),
                              static_cast<int>(key.size()),
                              reinterpret_cast<const unsigned char*>(data.data()),
                              data.size(),
                              digest,
                              &digest_len);
    if (res == nullptr) {
        return "";
    }
    return to_hex(digest, digest_len);
}

HardwareHashes compute_hardware_hashes() {
    std::string machine_id = read_first_line("/etc/machine-id");
    std::string hostname   = get_hostname_str();
    std::string fallback   = machine_id.empty() ? hostname : machine_id;

    // Motherboard: DMI board_serial (root) or machine-id fallback.
    std::string mb_raw = read_first_line("/sys/class/dmi/id/board_serial");
    if (mb_raw.empty()) {
        mb_raw = "mb:" + fallback;
    }

    // CPU: vendor_id + model name + cpu cores from /proc/cpuinfo.
    std::string cpu_raw = read_cpu_fingerprint();
    if (cpu_raw.empty()) {
        cpu_raw = "cpu:" + fallback;
    }

    // Storage: DMI product_uuid (root) or root block device + machine-id fallback.
    std::string ssd_raw = read_first_line("/sys/class/dmi/id/product_uuid");
    if (ssd_raw.empty()) {
        std::string root_dev = read_root_block_device();
        ssd_raw = "ssd:" + root_dev + ":" + fallback;
    }

    return HardwareHashes {
        sha256_hex(mb_raw),
        sha256_hex(cpu_raw),
        sha256_hex(ssd_raw),
    };
}

std::string get_hostname_str() {
    char buf[256];
    if (::gethostname(buf, sizeof(buf) - 1) != 0) {
        return "linux-unknown";
    }
    buf[sizeof(buf) - 1] = '\0';
    return std::string(buf);
}

std::string get_local_ip_str() {
    int fd = ::socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        return "127.0.0.1";
    }

    struct sockaddr_in dst {};
    dst.sin_family = AF_INET;
    dst.sin_port   = htons(1);
    ::inet_pton(AF_INET, "10.255.255.255", &dst.sin_addr);

    std::string ip = "127.0.0.1";
    if (::connect(fd, reinterpret_cast<struct sockaddr*>(&dst), sizeof(dst)) == 0) {
        struct sockaddr_in local {};
        socklen_t len = sizeof(local);
        if (::getsockname(fd, reinterpret_cast<struct sockaddr*>(&local), &len) == 0) {
            char buf[INET_ADDRSTRLEN];
            if (::inet_ntop(AF_INET, &local.sin_addr, buf, sizeof(buf)) != nullptr) {
                ip = buf;
            }
        }
    }
    ::close(fd);
    return ip;
}

std::string get_os_version_str() {
    struct utsname uts {};
    if (::uname(&uts) != 0) {
        return "Linux";
    }
    return std::string(uts.sysname) + " " + uts.release + " " + uts.machine;
}

std::string load_agent_id(const std::string& path) {
    std::ifstream file(path);
    if (!file.is_open()) {
        return "";
    }
    std::string id;
    std::getline(file, id);
    while (!id.empty() && (id.back() == '\r' || id.back() == '\n' || id.back() == ' ')) {
        id.pop_back();
    }
    return id;
}

bool save_agent_id(const std::string& path, const std::string& agent_id) {
    int fd = ::open(path.c_str(), O_CREAT | O_WRONLY | O_TRUNC | O_CLOEXEC, 0600);
    if (fd < 0) {
        log::warn("http", "failed to save agent_id to " + path + ": " + std::strerror(errno));
        return false;
    }
    std::string data = agent_id + "\n";
    ssize_t written = ::write(fd, data.data(), data.size());
    ::close(fd);
    return written == static_cast<ssize_t>(data.size());
}

std::string discover_c2_server(const std::string& secret, int port, int timeout_ms) {
    if (secret.empty()) {
        return "";
    }

    int fd = ::socket(AF_INET, SOCK_DGRAM | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) {
        log::warn("discovery", std::string("socket() failed: ") + std::strerror(errno));
        return "";
    }

    int reuse = 1;
    ::setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof(reuse));

    struct sockaddr_in addr {};
    addr.sin_family      = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    addr.sin_port        = htons(static_cast<uint16_t>(port));

    if (::bind(fd, reinterpret_cast<struct sockaddr*>(&addr), sizeof(addr)) == -1) {
        log::warn("discovery", std::string("bind() failed: ") + std::strerror(errno));
        ::close(fd);
        return "";
    }

    struct pollfd pfd {};
    pfd.fd     = fd;
    pfd.events = POLLIN;

    int rc = ::poll(&pfd, 1, timeout_ms);
    if (rc <= 0 || !(pfd.revents & POLLIN)) {
        ::close(fd);
        return "";
    }

    char buf[1024];
    ssize_t n = ::recv(fd, buf, sizeof(buf) - 1, 0);
    ::close(fd);
    if (n <= 0) {
        return "";
    }
    buf[n] = '\0';

    // Expected packet: C2_AUTH:<hex_hmac>:<timestamp>|<hostname>|<ip>
    std::string pkt(buf, static_cast<std::size_t>(n));
    const std::string prefix = "C2_AUTH:";
    if (pkt.rfind(prefix, 0) != 0) {
        return "";
    }

    std::size_t sep = pkt.find(':', prefix.size());
    if (sep == std::string::npos) {
        return "";
    }

    std::string recv_sig = pkt.substr(prefix.size(), sep - prefix.size());
    std::string payload  = pkt.substr(sep + 1);

    std::string expected_sig = hmac_sha256_hex(secret, payload);
    if (expected_sig.empty() || recv_sig.size() != expected_sig.size()) {
        log::warn("discovery", "UDP C2_AUTH rejected: signature length mismatch");
        return "";
    }
    if (CRYPTO_memcmp(recv_sig.data(), expected_sig.data(), expected_sig.size()) != 0) {
        log::warn("discovery", "UDP C2_AUTH rejected: invalid HMAC signature");
        return "";
    }

    std::size_t p1 = payload.find('|');
    std::size_t p2 = (p1 == std::string::npos) ? std::string::npos : payload.find('|', p1 + 1);
    if (p1 == std::string::npos || p2 == std::string::npos) {
        return "";
    }

    std::string ts_str = payload.substr(0, p1);
    std::string ip_str = payload.substr(p2 + 1);
    long long ts = std::atoll(ts_str.c_str());
    long long now = static_cast<long long>(std::time(nullptr));

    if (std::llabs(now - ts) > 30) {
        log::warn("discovery", "UDP C2_AUTH rejected: timestamp outside 30s replay window");
        return "";
    }

    struct in_addr dummy {};
    if (::inet_pton(AF_INET, ip_str.c_str(), &dummy) != 1) {
        log::warn("discovery", "UDP C2_AUTH rejected: invalid IPv4 address");
        return "";
    }

    std::string url = "http://" + ip_str + ":8000";
    log::info("discovery", "verified C2 server via UDP C2_AUTH: " + url);
    return url;
}

}  // namespace agentd
