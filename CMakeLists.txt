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
# message fields (e.g. hysteresisDebugOutMsg) expose recorder(). Written here
# so the source tree does not carry a package that only exists after the build.
file(MAKE_DIRECTORY "${PLUGIN_PKG_DIR}")
file(WRITE "${PLUGIN_PKG_DIR}/__init__.py" [=[import sys

from Basilisk.architecture import cSysModel as _cSysModel

# SWIG-generated wrappers import cSysModel by short name at module load time.
sys.modules.setdefault("cSysModel", _cSysModel)

# Register custom Message/Recorder bindings before loading SWIG module wrappers.
# Without this, plugin output messages expose only a bare SwigPyObject and
# lack methods such as recorder().
from . import messaging  # noqa: F401
from . import permanentMagnet  # noqa: F401
from . import hysteresisRods  # noqa: F401

__all__ = ["hysteresisRods", "permanentMagnet", "messaging"]
]=])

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
