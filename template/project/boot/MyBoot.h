#pragma once
#include <yomk/server/YomkServerApi.h>

#include <string>
#include <vector>

class MyBoot : public YomkBoot
{
public:
    MyBoot(const std::vector<std::string>& startSrvNames = {}) : m_startSrvNames(startSrvNames) {}
    int before() override;
    int start() override;
    int after() override;

private:
    std::vector<std::string> m_startSrvNames;
};
