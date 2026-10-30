/* Headless hardware compute smoke test: 1024 GPU results vs exact CPU values. */
#include <vulkan/vulkan.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(x) do { VkResult r_ = (x); if (r_ != VK_SUCCESS) { \
    fprintf(stderr, "%s: VkResult=%d at line %d\n", #x, r_, __LINE__); exit(2); } } while (0)
#define REQUIRE(x) do { if (!(x)) { fprintf(stderr, "failed: %s at %d\n", #x, __LINE__); exit(3); } } while (0)

int main(int argc, char **argv) {
    REQUIRE(argc == 2);
    FILE *shader_file = fopen(argv[1], "rb"); REQUIRE(shader_file);
    REQUIRE(fseek(shader_file, 0, SEEK_END) == 0);
    long shader_size = ftell(shader_file); REQUIRE(shader_size > 0 && shader_size % 4 == 0);
    rewind(shader_file);
    uint32_t *shader = malloc(shader_size); REQUIRE(shader);
    REQUIRE(fread(shader, 1, shader_size, shader_file) == (size_t)shader_size);
    fclose(shader_file);
    VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
        .pApplicationName = "rk3588-vulkan-compute-check", .apiVersion = VK_API_VERSION_1_1 };
    VkInstanceCreateInfo ici = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app };
    VkInstance instance; CHECK(vkCreateInstance(&ici, NULL, &instance));
    uint32_t count = 0; CHECK(vkEnumeratePhysicalDevices(instance, &count, NULL));
    REQUIRE(count > 0 && count < 16);
    VkPhysicalDevice physicals[16]; CHECK(vkEnumeratePhysicalDevices(instance, &count, physicals));
    VkPhysicalDevice physical = VK_NULL_HANDLE; VkPhysicalDeviceProperties props;
    for (uint32_t i = 0; i < count; i++) {
        vkGetPhysicalDeviceProperties(physicals[i], &props);
        if (props.vendorID == 0x13b5 && props.deviceType != VK_PHYSICAL_DEVICE_TYPE_CPU &&
            (strstr(props.deviceName, "G610") || strstr(props.deviceName, "g610"))) {
            physical = physicals[i]; break;
        }
    }
    REQUIRE(physical != VK_NULL_HANDLE);
    printf("DEVICE=%s VENDOR=0x%x API=%u.%u.%u\n", props.deviceName, props.vendorID,
        VK_VERSION_MAJOR(props.apiVersion), VK_VERSION_MINOR(props.apiVersion), VK_VERSION_PATCH(props.apiVersion));
    uint32_t families = 0; vkGetPhysicalDeviceQueueFamilyProperties(physical, &families, NULL);
    REQUIRE(families > 0 && families < 32);
    VkQueueFamilyProperties qprops[32]; vkGetPhysicalDeviceQueueFamilyProperties(physical, &families, qprops);
    uint32_t family = UINT32_MAX;
    for (uint32_t i = 0; i < families; i++) if (qprops[i].queueFlags & VK_QUEUE_COMPUTE_BIT) { family = i; break; }
    REQUIRE(family != UINT32_MAX);
    float priority = 1.0f;
    VkDeviceQueueCreateInfo qci = { .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
        .queueFamilyIndex = family, .queueCount = 1, .pQueuePriorities = &priority };
    VkDeviceCreateInfo dci = { .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
        .queueCreateInfoCount = 1, .pQueueCreateInfos = &qci };
    VkDevice device; CHECK(vkCreateDevice(physical, &dci, NULL, &device));
    VkQueue queue; vkGetDeviceQueue(device, family, 0, &queue);
    const uint32_t words = 1024;
    VkBufferCreateInfo bci = { .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
        .size = words * sizeof(uint32_t), .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
        .sharingMode = VK_SHARING_MODE_EXCLUSIVE };
    VkBuffer buffer; CHECK(vkCreateBuffer(device, &bci, NULL, &buffer));
    VkMemoryRequirements req; vkGetBufferMemoryRequirements(device, buffer, &req);
    VkPhysicalDeviceMemoryProperties memprops; vkGetPhysicalDeviceMemoryProperties(physical, &memprops);
    uint32_t memory_type = UINT32_MAX;
    for (uint32_t i = 0; i < memprops.memoryTypeCount; i++) {
        if ((req.memoryTypeBits & (1u << i)) &&
            (memprops.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT)) {
            memory_type = i;
            if (memprops.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT) break;
        }
    }
    REQUIRE(memory_type != UINT32_MAX);
    VkMemoryAllocateInfo mai = { .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
        .allocationSize = req.size, .memoryTypeIndex = memory_type };
    VkDeviceMemory memory; CHECK(vkAllocateMemory(device, &mai, NULL, &memory));
    CHECK(vkBindBufferMemory(device, buffer, memory, 0));
    uint32_t *mapped; CHECK(vkMapMemory(device, memory, 0, VK_WHOLE_SIZE, 0, (void **)&mapped));
    for (uint32_t i = 0; i < words; i++) mapped[i] = 0xdeadbeef;
    VkMappedMemoryRange range = { .sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,
        .memory = memory, .offset = 0, .size = VK_WHOLE_SIZE };
    CHECK(vkFlushMappedMemoryRanges(device, 1, &range));
    VkDescriptorSetLayoutBinding binding = { .binding = 0,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = 1,
        .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT };
    VkDescriptorSetLayoutCreateInfo slci = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
        .bindingCount = 1, .pBindings = &binding };
    VkDescriptorSetLayout layout; CHECK(vkCreateDescriptorSetLayout(device, &slci, NULL, &layout));
    VkDescriptorPoolSize pool_size = { VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1 };
    VkDescriptorPoolCreateInfo dpci = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
        .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &pool_size };
    VkDescriptorPool pool; CHECK(vkCreateDescriptorPool(device, &dpci, NULL, &pool));
    VkDescriptorSetAllocateInfo dsai = { .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
        .descriptorPool = pool, .descriptorSetCount = 1, .pSetLayouts = &layout };
    VkDescriptorSet set; CHECK(vkAllocateDescriptorSets(device, &dsai, &set));
    VkDescriptorBufferInfo dbi = { .buffer = buffer, .offset = 0, .range = bci.size };
    VkWriteDescriptorSet write = { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
        .dstSet = set, .dstBinding = 0, .descriptorCount = 1,
        .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = &dbi };
    vkUpdateDescriptorSets(device, 1, &write, 0, NULL);
    VkPipelineLayoutCreateInfo plci = { .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
        .setLayoutCount = 1, .pSetLayouts = &layout };
    VkPipelineLayout pipeline_layout; CHECK(vkCreatePipelineLayout(device, &plci, NULL, &pipeline_layout));
    VkShaderModuleCreateInfo smci = { .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
        .codeSize = shader_size, .pCode = shader };
    VkShaderModule module; CHECK(vkCreateShaderModule(device, &smci, NULL, &module));
    VkComputePipelineCreateInfo cpci = { .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
        .stage = { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
            .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = module, .pName = "main" }, .layout = pipeline_layout };
    VkPipeline pipeline; CHECK(vkCreateComputePipelines(device, VK_NULL_HANDLE, 1, &cpci, NULL, &pipeline));
    VkCommandPoolCreateInfo cpi = { .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, .queueFamilyIndex = family };
    VkCommandPool command_pool; CHECK(vkCreateCommandPool(device, &cpi, NULL, &command_pool));
    VkCommandBufferAllocateInfo cbai = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        .commandPool = command_pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 };
    VkCommandBuffer command; CHECK(vkAllocateCommandBuffers(device, &cbai, &command));
    VkCommandBufferBeginInfo begin = { .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO };
    CHECK(vkBeginCommandBuffer(command, &begin));
    VkMemoryBarrier before = { .sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
        .srcAccessMask = VK_ACCESS_HOST_WRITE_BIT, .dstAccessMask = VK_ACCESS_SHADER_WRITE_BIT };
    vkCmdPipelineBarrier(command, VK_PIPELINE_STAGE_HOST_BIT, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT,
        0, 1, &before, 0, NULL, 0, NULL);
    vkCmdBindPipeline(command, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline);
    vkCmdBindDescriptorSets(command, VK_PIPELINE_BIND_POINT_COMPUTE, pipeline_layout, 0, 1, &set, 0, NULL);
    vkCmdDispatch(command, words / 64, 1, 1);
    VkMemoryBarrier after = { .sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
        .srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT };
    vkCmdPipelineBarrier(command, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
        0, 1, &after, 0, NULL, 0, NULL);
    CHECK(vkEndCommandBuffer(command));
    VkFenceCreateInfo fci = { .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO };
    VkFence fence; CHECK(vkCreateFence(device, &fci, NULL, &fence));
    VkSubmitInfo submit = { .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO, .commandBufferCount = 1, .pCommandBuffers = &command };
    CHECK(vkQueueSubmit(queue, 1, &submit, fence));
    CHECK(vkWaitForFences(device, 1, &fence, VK_TRUE, 10000000000ull));
    CHECK(vkInvalidateMappedMemoryRanges(device, 1, &range));
    for (uint32_t i = 0; i < words; i++) {
        uint32_t expected = (i * 17u) ^ 0x5a5a5a5au;
        if (mapped[i] != expected) { fprintf(stderr, "word %u: %08x expected %08x\n", i, mapped[i], expected); return 4; }
    }
    FILE *maps = fopen("process-maps.txt", "w"), *proc = fopen("/proc/self/maps", "r");
    if (maps && proc) { char line[2048]; while (fgets(line, sizeof line, proc)) fputs(line, maps); }
    if (maps) fclose(maps);
    if (proc) fclose(proc);
    printf("{\"result\":\"PASS\",\"api\":\"Vulkan compute\",\"words\":%u,\"device\":\"%s\",\"vendor\":%u}\n", words, props.deviceName, props.vendorID);
    CHECK(vkDeviceWaitIdle(device));
    vkUnmapMemory(device, memory); vkDestroyFence(device, fence, NULL);
    vkDestroyCommandPool(device, command_pool, NULL); vkDestroyPipeline(device, pipeline, NULL);
    vkDestroyShaderModule(device, module, NULL); vkDestroyPipelineLayout(device, pipeline_layout, NULL);
    vkDestroyDescriptorPool(device, pool, NULL); vkDestroyDescriptorSetLayout(device, layout, NULL);
    vkDestroyBuffer(device, buffer, NULL); vkFreeMemory(device, memory, NULL);
    vkDestroyDevice(device, NULL); vkDestroyInstance(instance, NULL); free(shader);
    return 0;
}
