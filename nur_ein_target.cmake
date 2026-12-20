# Wird beim Einrichten von INAV eingebunden (CMAKE_PROJECT_INCLUDE in inav_build.py).
# INAV legt sonst alle rund 260 Target-Ordner an. Die Build-Datei waere dann ueber 1 GB gross,
# und ninja braeuchte mehr als 3 GB Arbeitsspeicher.
macro(add_subdirectory _dir)
    get_filename_component(_name "${_dir}" NAME)
    if(NOT CMAKE_CURRENT_SOURCE_DIR MATCHES "/src/main/target$" OR _name STREQUAL "${INAV_TARGET_DIR}")
        _add_subdirectory(${_dir} ${ARGN})
    endif()
endmacro()
