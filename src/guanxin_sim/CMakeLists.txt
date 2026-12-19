cmake_minimum_required(VERSION 3.8)
project(guanxin_sim)

if(CMAKE_COMPILER_IS_GNUCXX OR CMAKE_CXX_COMPILER_ID MATCHES "Clang")
  add_compile_options(-Wall -Wextra -Wpedantic)
endif()

find_package(ament_cmake REQUIRED)

# Install launch, worlds, models, and scripts directories into share/guanxin_sim/
install(DIRECTORY
  launch
  worlds
  models
  scripts
  DESTINATION share/${PROJECT_NAME}
)

ament_package()
