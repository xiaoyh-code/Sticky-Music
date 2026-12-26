cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(sticky_music)
if(NOT CONFIG_SPIRAM OR NOT CONFIG_SPIRAM_MODE_OCT OR NOT CONFIG_SPIRAM_BOOT_INIT
   OR NOT (CONFIG_SPIRAM_USE_MALLOC OR CONFIG_SPIRAM_USE_CAPS_ALLOC))
    message(FATAL_ERROR "Sticky display requires boot-initialized octal PSRAM")
endif()
