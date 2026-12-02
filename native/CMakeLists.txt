# Prisma RGB — compila o núcleo do OpenRGB (sem Qt/GUI) como biblioteca
# compartilhada, com a ponte em C de bridge/.
#
#   python native/fetch_openrgb.py
#   cmake -S native -B native/build -DCMAKE_BUILD_TYPE=Release
#   cmake --build native/build --config Release --parallel
#
# SPDX-License-Identifier: GPL-2.0-or-later

cmake_minimum_required(VERSION 3.20)
project(prisma_openrgb LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

set(ORGB "${CMAKE_CURRENT_SOURCE_DIR}/third_party/OpenRGB" CACHE PATH "Código do OpenRGB")
if(NOT EXISTS "${ORGB}/ResourceManager.cpp")
    message(FATAL_ERROR "OpenRGB não encontrado em ${ORGB}. Rode: python native/fetch_openrgb.py")
endif()
set(OPENRGB_VERSION_STR "1.1")

if(WIN32)
    set(OS_TAG Windows)
elseif(APPLE)
    set(OS_TAG MacOS)
else()
    set(OS_TAG Linux)
endif()

# ---------------------------------------------------------------------------
# Controladores: todos os .cpp, tirando os específicos de outros sistemas.
# Um arquivo "X_Windows_Linux.cpp" vale para Windows e Linux (mesma regra do
# OpenRGB.pro).
# ---------------------------------------------------------------------------
file(GLOB_RECURSE CONTROLLER_CPP CONFIGURE_DEPENDS "${ORGB}/Controllers/*.cpp")
set(CONTROLLER_SOURCES "")
foreach(f IN LISTS CONTROLLER_CPP)
    get_filename_component(name "${f}" NAME)
    if(name MATCHES "_(Windows|Linux|FreeBSD|MacOS)")
        if(name MATCHES "_${OS_TAG}")
            list(APPEND CONTROLLER_SOURCES "${f}")
        endif()
    else()
        list(APPEND CONTROLLER_SOURCES "${f}")
    endif()
endforeach()

# Arquivos .cpp que o próprio OpenRGB inclui dentro de outro .cpp (compilá-los
# à parte duplicaria símbolos)
list(FILTER CONTROLLER_SOURCES EXCLUDE REGEX "GenesisXenon200Controller/GenesisXenon200Controller\\.cpp$")

file(GLOB_RECURSE CONTROLLER_H CONFIGURE_DEPENDS "${ORGB}/Controllers/*.h")
set(CONTROLLER_INCLUDES "")
foreach(h IN LISTS CONTROLLER_H)
    get_filename_component(dir "${h}" DIRECTORY)
    list(APPEND CONTROLLER_INCLUDES "${dir}")
endforeach()
list(REMOVE_DUPLICATES CONTROLLER_INCLUDES)

# hueplusplus (Philips Hue)
file(GLOB HUE_SOURCES "${ORGB}/dependencies/hueplusplus-1.2.0/src/*.cpp")
list(FILTER HUE_SOURCES EXCLUDE REGEX "(Win|Lin)HttpHandler\\.cpp$")

# hsv.h/.cpp ficam em qt/ mas são C puro (sem Qt); copiamos só eles
configure_file(${ORGB}/qt/hsv.h ${CMAKE_CURRENT_BINARY_DIR}/shim/hsv.h COPYONLY)

set(CORE_SOURCES
    ${ORGB}/qt/hsv.cpp
    ${ORGB}/cli.cpp
    ${ORGB}/DetectionManager.cpp
    ${ORGB}/dmiinfo/dmiinfo.cpp
    ${ORGB}/JsonUtils.cpp
    ${ORGB}/LogManager.cpp
    ${ORGB}/NetworkClient.cpp
    ${ORGB}/NetworkProtocol.cpp
    ${ORGB}/NetworkServer.cpp
    ${ORGB}/ProfileManager.cpp
    ${ORGB}/ResourceManager.cpp
    ${ORGB}/SPDAccessor/DDR4DirectAccessor.cpp
    ${ORGB}/SPDAccessor/DDR5DirectAccessor.cpp
    ${ORGB}/SPDAccessor/SPDAccessor.cpp
    ${ORGB}/SPDAccessor/SPDDetector.cpp
    ${ORGB}/SPDAccessor/SPDWrapper.cpp
    ${ORGB}/SettingsManager.cpp
    ${ORGB}/i2c_smbus/i2c_smbus.cpp
    ${ORGB}/i2c_tools/i2c_tools.cpp
    ${ORGB}/interop/DeviceGuard.cpp
    ${ORGB}/interop/DeviceGuardLock.cpp
    ${ORGB}/interop/DeviceGuardManager.cpp
    ${ORGB}/net_port/net_port.cpp
    ${ORGB}/serial_port/serial_port.cpp
    ${ORGB}/MathUtils.cpp
    ${ORGB}/StringUtils.cpp
    ${ORGB}/AutoStart/AutoStart.cpp
    ${ORGB}/KeyboardLayoutManager/KeyboardLayoutManager.cpp
    ${ORGB}/RGBController/RGBController.cpp
    ${ORGB}/RGBController/RGBController_Dummy.cpp
    ${ORGB}/RGBController/RGBControllerKeyNames.cpp
    ${ORGB}/RGBController/RGBController_Network.cpp
    ${ORGB}/RGBController/RGBController_Virtual.cpp
    ${ORGB}/dependencies/libe131/src/e131.c
)

set(INCLUDE_DIRS
    ${ORGB}
    ${CMAKE_CURRENT_BINARY_DIR}/shim
    ${CONTROLLER_INCLUDES}
    ${ORGB}/dependencies/CRCpp
    ${ORGB}/dependencies/hueplusplus-1.2.0/include
    ${ORGB}/dependencies/hueplusplus-1.2.0/include/hueplusplus
    ${ORGB}/dependencies/httplib
    ${ORGB}/dependencies/json
    ${ORGB}/dependencies/mdns
    ${ORGB}/dependencies/stb
    ${ORGB}/dependencies/libe131/src
    ${ORGB}/dependencies/NVFC
    ${ORGB}/dmiinfo
    ${ORGB}/hidapi_wrapper
    ${ORGB}/i2c_smbus
    ${ORGB}/i2c_tools
    ${ORGB}/interop
    ${ORGB}/net_port
    ${ORGB}/pci_ids
    ${ORGB}/scsiapi
    ${ORGB}/serial_port
    ${ORGB}/super_io
    ${ORGB}/AutoStart
    ${ORGB}/KeyboardLayoutManager
    ${ORGB}/RGBController
    ${ORGB}/SPDAccessor
    ${ORGB}/SuspendResume
)

set(DEFS
    VERSION_STRING="${OPENRGB_VERSION_STR}"
    BUILDDATE_STRING="prisma-rgb"
    GIT_COMMIT_ID="release_1.1"
    GIT_COMMIT_DATE=""
    GIT_BRANCH="release_1.1"
    PRISMA_OPENRGB_VERSION="${OPENRGB_VERSION_STR}"
)

set(PLATFORM_SOURCES "")
set(PLATFORM_LIBS "")

if(WIN32)
    set(DEP ${ORGB}/dependencies)
    list(APPEND PLATFORM_SOURCES
        ${DEP}/hueplusplus-1.2.0/src/WinHttpHandler.cpp
        ${DEP}/NVFC/nvapi.cpp
        ${ORGB}/i2c_smbus/Windows/i2c_smbus_amdadl.cpp
        ${ORGB}/i2c_smbus/Windows/i2c_smbus_nvapi.cpp
        ${ORGB}/i2c_smbus/Windows/i2c_smbus_pawnio.cpp
        ${ORGB}/super_io/super_io_pawnio.cpp
        ${ORGB}/scsiapi/scsiapi_windows.c
        ${ORGB}/serial_port/find_usb_serial_port_win.cpp
        ${ORGB}/wmi/wmi.cpp
        ${ORGB}/AutoStart/AutoStart-Windows.cpp
    )
    list(APPEND INCLUDE_DIRS
        ${DEP}/display-library/include
        ${DEP}/hidapi-hotplug-win/include
        ${DEP}/libusb-1.0.27/include
        ${DEP}/mbedtls-3.2.1/include
        ${DEP}/PawnIO
        ${ORGB}/i2c_smbus/Windows
        ${ORGB}/wmi
    )
    list(APPEND DEFS _MBCS WIN32 _CRT_SECURE_NO_WARNINGS _WINSOCK_DEPRECATED_NO_WARNINGS WIN32_LEAN_AND_MEAN
                     HID_HOTPLUG_ENABLED=1 NOMINMAX)
    list(APPEND PLATFORM_LIBS
        ws2_32 iphlpapi winmm setupapi wbemuuid ole32 oleaut32 winhttp bcrypt crypt32 advapi32 user32
        ${DEP}/libusb-1.0.27/VS2019/MS64/dll/libusb-1.0.lib
        ${DEP}/hidapi-hotplug-win/x64/hidapi-hotplug.lib
        ${DEP}/mbedtls-3.2.1/lib/x64/mbedtls.lib
        ${DEP}/mbedtls-3.2.1/lib/x64/mbedx509.lib
        ${DEP}/mbedtls-3.2.1/lib/x64/mbedcrypto.lib
        ${DEP}/PawnIO/PawnIOLib.lib
    )
else()
    find_package(PkgConfig REQUIRED)
    pkg_check_modules(LIBUSB REQUIRED libusb-1.0)
    pkg_check_modules(HIDAPI_HP QUIET hidapi-hotplug-hidraw)
    if(HIDAPI_HP_FOUND)
        set(HIDAPI_LIBRARIES ${HIDAPI_HP_LIBRARIES})
        set(HIDAPI_INCLUDE_DIRS ${HIDAPI_HP_INCLUDE_DIRS})
        list(APPEND DEFS HID_HOTPLUG_ENABLED=1)
    else()
        pkg_check_modules(HIDAPI REQUIRED hidapi-hidraw)
    endif()
    list(APPEND PLATFORM_SOURCES
        ${ORGB}/dependencies/hueplusplus-1.2.0/src/LinHttpHandler.cpp
        ${ORGB}/dependencies/NVFC/nvapi.cpp
        ${ORGB}/i2c_smbus/Linux/i2c_smbus_linux.cpp
        ${ORGB}/scsiapi/scsiapi_linux.c
        ${ORGB}/serial_port/find_usb_serial_port_linux.cpp
        ${ORGB}/SPDAccessor/EE1004Accessor_Linux.cpp
        ${ORGB}/SPDAccessor/SPD5118Accessor_Linux.cpp
        ${ORGB}/super_io/super_io.cpp
        ${ORGB}/AutoStart/AutoStart-Linux.cpp
    )
    list(APPEND INCLUDE_DIRS ${ORGB}/i2c_smbus/Linux ${LIBUSB_INCLUDE_DIRS} ${HIDAPI_INCLUDE_DIRS})
    if(EXISTS /usr/include/mbedtls3)
        list(APPEND INCLUDE_DIRS /usr/include/mbedtls3)
    endif()
    list(APPEND PLATFORM_LIBS ${LIBUSB_LIBRARIES} ${HIDAPI_LIBRARIES} mbedx509 mbedtls mbedcrypto dl pthread)
endif()

add_library(prisma_openrgb SHARED
    bridge/prisma_openrgb.cpp
    ${CORE_SOURCES}
    ${HUE_SOURCES}
    ${CONTROLLER_SOURCES}
    ${PLATFORM_SOURCES}
)
target_include_directories(prisma_openrgb PRIVATE bridge ${INCLUDE_DIRS})
target_compile_definitions(prisma_openrgb PRIVATE ${DEFS})
target_link_libraries(prisma_openrgb PRIVATE ${PLATFORM_LIBS})
target_precompile_headers(prisma_openrgb PRIVATE $<$<COMPILE_LANGUAGE:CXX>:${ORGB}/precompiled_header.h>)

if(MSVC)
    target_compile_options(prisma_openrgb PRIVATE /utf-8 /bigobj /MP /W0)
else()
    target_compile_options(prisma_openrgb PRIVATE -w)
    # só a ponte é exportada; evita conflitos de símbolos com outras bibliotecas
    set_target_properties(prisma_openrgb PROPERTIES CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON)
endif()

set_target_properties(prisma_openrgb PROPERTIES OUTPUT_NAME prisma_openrgb PREFIX "")

# DLL do método avançado "Razer Chroma" (opcional): vai para a pasta do jogo no lugar da RzChromaSDK64.dll e
# repassa a luz para o Syntra por memória compartilhada. CRT estático: não depende do runtime estar no jogo.
if(WIN32)
    add_library(syntra_chroma SHARED chroma_wrapper/syntra_chroma.c)
    set_target_properties(syntra_chroma PROPERTIES OUTPUT_NAME RzChromaSDK64 PREFIX ""
                          MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
    target_compile_options(syntra_chroma PRIVATE /W3)
endif()
