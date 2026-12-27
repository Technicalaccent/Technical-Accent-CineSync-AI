@echo off
rem Run in an empty build folder with CMake and VS 2022 x64. Supply the source ZIP path.
tar.exe -xf "%~1" || exit /b 1
cmake -S libsndfile-31d95ae2222bef10f5215354060926f8be3e42e3 -B obj -G "Visual Studio 17 2022" -A x64 -DBUILD_SHARED_LIBS=ON -DENABLE_EXTERNAL_LIBS=OFF -DENABLE_MPEG=OFF -DBUILD_TESTING=OFF -DBUILD_PROGRAMS=OFF -DBUILD_EXAMPLES=OFF -DENABLE_STATIC_RUNTIME=OFF -DENABLE_CPACK=OFF || exit /b 1
cmake --build obj --config Release --target sndfile --parallel 4
