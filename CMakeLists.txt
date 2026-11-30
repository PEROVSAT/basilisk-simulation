# =============================================================================
# Boilerplate — copy verbatim from bsk-sdk quick-start, do not modify.
# =============================================================================
cmake_minimum_required(VERSION 3.26)
project(perovsat_plugins LANGUAGES C CXX)

find_package(Python3 REQUIRED COMPONENTS Interpreter Development.Module NumPy)

# Locate bsk-sdk from the active Python environment.
execute_process(
  COMMAND "${Python3_EXECUTABLE}" -c
    "import bsk_sdk; print(bsk_sdk.cmake_config_dir(), end='')"
  OUTPUT_VARIABLE bsk_sdk_dir
  RESULT_VARIABLE rc
)
if(NOT rc EQUAL 0 OR bsk_sdk_dir STREQUAL "")
  message(FATAL_ERROR
    "bsk-sdk not found. Run: pip install bsk-sdk==2.10.2")
endif()
file(TO_CMAKE_PATH "${bsk_sdk_dir}" bsk_sdk_dir)
set(bsk-sdk_DIR "${bsk_sdk_dir}")
find_package(bsk-sdk CONFIG REQUIRED)

# =============================================================================
# Plugin modules
# =============================================================================

set(PLUGIN_PKG_DIR "${SKBUILD_PLATLIB_DIR}/perovsat_plugins")

# Package init imports generated messaging before SWIG wrappers so custom
# message fields (e.g. hysteresisDebugOutMsg) expose recorder().
configure_file(
  "${CMAKE_CURRENT_SOURCE_DIR}/python/perovsat_plugins/__init__.py"
  "${PLUGIN_PKG_DIR}/__init__.py"
  COPYONLY
)

# permanentMagnet — C++ DynamicEffector that applies a permanent dipole torque.
bsk_add_swig_module(
  TARGET permanentMagnet
  INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/permanentMagnet/permanentMagnet.i"
  SOURCES   "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/permanentMagnet/permanentMagnet.cpp"
  INCLUDE_DIRS
    "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/permanentMagnet"
  OUTPUT_DIR "${PLUGIN_PKG_DIR}"
)

# hysteresisRods — C++ StateEffector implementing Flatley–Henretty hysteresis
# rod model for passive magnetic attitude detumbling.
bsk_add_swig_module(
  TARGET hysteresisRods
  INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/hysteresisRods/hysteresisRods.i"
  SOURCES   "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/hysteresisRods/hysteresisRods.cpp"
  INCLUDE_DIRS
    "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/hysteresisRods"
    "${CMAKE_CURRENT_SOURCE_DIR}/messages"
  OUTPUT_DIR "${PLUGIN_PKG_DIR}"
)

bsk_generate_messages(
  OUTPUT_DIR "${PLUGIN_PKG_DIR}/messaging"
  MSG_HEADERS
    "${CMAKE_CURRENT_SOURCE_DIR}/messages/HysteresisDebugMsgPayload.h"
)

# perovsat-protocol — C11 codec for HITL bench frames. A sibling checkout is
# used when present (the FlatSat west workspace layout, also mounted by the
# Makefile's Docker runs); otherwise a pinned commit is fetched.
set(PEROVSAT_PROTOCOL_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/../perovsat-protocol"
  CACHE PATH "perovsat-protocol source checkout")
if(EXISTS "${PEROVSAT_PROTOCOL_ROOT}/simulation/frame/frame.h")
  add_subdirectory("${PEROVSAT_PROTOCOL_ROOT}" perovsat-protocol EXCLUDE_FROM_ALL)
else()
  include(FetchContent)
  FetchContent_Declare(perovsat_protocol
    GIT_REPOSITORY https://github.com/PEROVSAT/perovsat-protocol.git
    GIT_TAG 4afb3c143f1aab69f2dac92f98ca8f71be7d0a96
    EXCLUDE_FROM_ALL
  )
  FetchContent_MakeAvailable(perovsat_protocol)
endif()
# Static archives linked into a Python extension module.
set_target_properties(perovsat_protocol_core perovsat_protocol_simulation
  PROPERTIES POSITION_INDEPENDENT_CODE ON)

# imuStimulus — fills a perovsat-protocol IMU stimulus sample from spacecraft
# truth and serializes bench frames for the HITL bridge.
bsk_add_swig_module(
  TARGET imuStimulus
  INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/imuStimulus/imuStimulus.i"
  SOURCES   "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/imuStimulus/imuStimulus.cpp"
  INCLUDE_DIRS
    "${CMAKE_CURRENT_SOURCE_DIR}/ExternalModules/imuStimulus"
  LINK_LIBS perovsat_protocol_simulation
  OUTPUT_DIR "${PLUGIN_PKG_DIR}"
)

# Protocol requests C11, but the Basilisk 2.10.2 SDK uses the legacy MSVC
# expansion of empty variadic arguments in BSK_PRINT. Visual Studio projects
# share compile options for C and C++, so set the option on this target.
if(MSVC)
  target_compile_options(imuStimulus PRIVATE /Zc:preprocessor-)
endif()
