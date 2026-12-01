#include <yomk/server/YomkServerApi.h>
#include <yomk/log/YomkLoggerApi.h>

#include "boot/MyBoot.h"

using namespace yomk::payload;

int main(int argc, char* argv[])
{
    yomk::server().boot(std::make_unique<MyBoot>(std::vector<std::string>{"/ConfigService"})).run();
    yomk::log().info("running, press Enter to exit.");
    getchar();
    return 0;
}
