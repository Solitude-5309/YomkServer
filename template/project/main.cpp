#include <yomk/server/YomkServerApi.h>
#include <yomk/log/YomkLoggerApi.h>

#include "ConsoleUtf8.h"
#include "boot/MyBoot.h"

using namespace yomk::payload;

int main(int argc, char* argv[])
{
    ConsoleUtf8::setup();  // Windows 控制台按 UTF-8 解码中文日志（重定向输出不受影响）
    yomk::server().boot(std::make_unique<MyBoot>(std::vector<std::string>{"/ConfigService"})).run();
    yomk::log().info("running, press Enter to exit.");
    getchar();
    return 0;
}
