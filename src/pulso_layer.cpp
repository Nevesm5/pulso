// Camada Vulkan do Pulso: só conta quadros e grava o FPS em ~/.cache/pulso/fps
#include <vulkan/vulkan.h>
#include <vulkan/vk_layer.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <mutex>
#include <string>

static std::mutex m;
static std::map<void*, VkInstance> instances;
static std::map<void*, PFN_vkGetInstanceProcAddr> gipa;
static std::map<void*, PFN_vkGetDeviceProcAddr> gdpa;
static std::map<void*, PFN_vkQueuePresentKHR> presents;
static void* key(const void* handle) { return *(void* const*)handle; }

// Sem a variável PULSO, só conta em processos com cara de jogo (e com o modo automático ligado)
static bool should_count() {
    if (getenv("PULSO")) return true;
    const char* home = getenv("HOME");
    if (!home) return false;
    FILE* flag = fopen((std::string(home) + "/.config/pulso/auto").c_str(), "r");
    if (!flag) return false;
    fclose(flag);
    const char* id = getenv("SteamAppId");
    if (id && strcmp(id, "0") && strcmp(id, "769")) return true;  // 769 é a própria Steam
    return getenv("STEAM_COMPAT_DATA_PATH") || getenv("WINEPREFIX");
}

static void count_frame() {
    static const bool enabled = should_count();
    if (!enabled) return;
    using clock = std::chrono::steady_clock;
    static auto start = clock::now();
    static int frames = 0;
    static auto last = start;
    static double worst = 0;
    auto tick = clock::now();
    double ms = std::chrono::duration<double, std::milli>(tick - last).count();
    last = tick;
    if (ms > worst && ms < 1000) worst = ms;
    frames++;
    double s = std::chrono::duration<double>(clock::now() - start).count();
    if (s < 0.5) return;
    const char* home = getenv("HOME");
    if (home) {
        std::string path = std::string(home) + "/.cache/pulso/fps";
        if (FILE* f = fopen(path.c_str(), "w")) {
            fprintf(f, "%.0f %.1f %.1f\n", frames / s, 1000 * s / frames, worst);
            fclose(f);
        }
    }
    frames = 0;
    worst = 0;
    start = clock::now();
}

static VKAPI_ATTR VkResult VKAPI_CALL pulso_present(VkQueue queue, const VkPresentInfoKHR* info) {
    PFN_vkQueuePresentKHR next;
    {
        std::lock_guard<std::mutex> lock(m);
        next = presents[key(queue)];
        count_frame();
    }
    return next(queue, info);
}

static VKAPI_ATTR VkResult VKAPI_CALL pulso_create_instance(
        const VkInstanceCreateInfo* info, const VkAllocationCallbacks* alloc, VkInstance* out) {
    auto* chain = (VkLayerInstanceCreateInfo*)info->pNext;
    while (chain && !(chain->sType == VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO &&
                      chain->function == VK_LAYER_LINK_INFO))
        chain = (VkLayerInstanceCreateInfo*)chain->pNext;
    if (!chain) return VK_ERROR_INITIALIZATION_FAILED;
    auto next = chain->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    chain->u.pLayerInfo = chain->u.pLayerInfo->pNext;
    auto create = (PFN_vkCreateInstance)next(VK_NULL_HANDLE, "vkCreateInstance");
    VkResult result = create(info, alloc, out);
    if (result == VK_SUCCESS) {
        std::lock_guard<std::mutex> lock(m);
        instances[key(*out)] = *out;
        gipa[key(*out)] = next;
    }
    return result;
}

static VKAPI_ATTR VkResult VKAPI_CALL pulso_create_device(
        VkPhysicalDevice phys, const VkDeviceCreateInfo* info,
        const VkAllocationCallbacks* alloc, VkDevice* out) {
    auto* chain = (VkLayerDeviceCreateInfo*)info->pNext;
    while (chain && !(chain->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO &&
                      chain->function == VK_LAYER_LINK_INFO))
        chain = (VkLayerDeviceCreateInfo*)chain->pNext;
    if (!chain) return VK_ERROR_INITIALIZATION_FAILED;
    auto next_i = chain->u.pLayerInfo->pfnNextGetInstanceProcAddr;
    auto next_d = chain->u.pLayerInfo->pfnNextGetDeviceProcAddr;
    chain->u.pLayerInfo = chain->u.pLayerInfo->pNext;
    VkInstance instance;
    {
        std::lock_guard<std::mutex> lock(m);
        instance = instances[key(phys)];
    }
    auto create = (PFN_vkCreateDevice)next_i(instance, "vkCreateDevice");
    VkResult result = create(phys, info, alloc, out);
    if (result == VK_SUCCESS) {
        std::lock_guard<std::mutex> lock(m);
        gdpa[key(*out)] = next_d;
        presents[key(*out)] = (PFN_vkQueuePresentKHR)next_d(*out, "vkQueuePresentKHR");
    }
    return result;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL pulso_gdpa(VkDevice device, const char* name) {
    PFN_vkGetDeviceProcAddr next;
    {
        std::lock_guard<std::mutex> lock(m);
        next = gdpa[key(device)];
    }
    PFN_vkVoidFunction fn = next(device, name);
    if (!strcmp(name, "vkGetDeviceProcAddr")) return (PFN_vkVoidFunction)pulso_gdpa;
    if (fn && !strcmp(name, "vkQueuePresentKHR")) return (PFN_vkVoidFunction)pulso_present;
    return fn;
}

static VKAPI_ATTR PFN_vkVoidFunction VKAPI_CALL pulso_gipa(VkInstance instance, const char* name) {
    if (!strcmp(name, "vkGetInstanceProcAddr")) return (PFN_vkVoidFunction)pulso_gipa;
    if (!strcmp(name, "vkCreateInstance")) return (PFN_vkVoidFunction)pulso_create_instance;
    if (!strcmp(name, "vkCreateDevice")) return (PFN_vkVoidFunction)pulso_create_device;
    if (!strcmp(name, "vkGetDeviceProcAddr")) return (PFN_vkVoidFunction)pulso_gdpa;
    if (!instance) return nullptr;
    PFN_vkGetInstanceProcAddr next;
    {
        std::lock_guard<std::mutex> lock(m);
        next = gipa[key(instance)];
    }
    return next(instance, name);
}

extern "C" __attribute__((visibility("default"))) VKAPI_ATTR VkResult VKAPI_CALL
vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface* iface) {
    iface->loaderLayerInterfaceVersion = 2;
    iface->pfnGetInstanceProcAddr = pulso_gipa;
    iface->pfnGetDeviceProcAddr = pulso_gdpa;
    iface->pfnGetPhysicalDeviceProcAddr = nullptr;
    return VK_SUCCESS;
}
