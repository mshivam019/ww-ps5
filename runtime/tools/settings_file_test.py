#!/usr/bin/env python3
"""Exercise the actual SDL settings loader/get entry point without SDL or game data.

Run: python3 runtime/tools/settings_file_test.py
CXX may name a C++17 compiler. The small harness takes the production function
bodies verbatim so this regression test does not maintain a second parser.
On Windows the harness sets binary CRT defaults to reproduce POSIX file reads.
"""
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / 'src/gfx/vulkan/overlay_sdl.cpp'


class SettingsFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory(prefix='wwhd-settings-test-')
        cls.root = Path(cls.work.name)
        source = SOURCE.read_text()
        loader = source[source.index('std::string path() {'):source.index('void save_locked() {')]
        getter = source[source.index('bool get(const char* key, std::string& value) {'):source.index('void set(const char* key,')]
        core = (SOURCE.parents[2] / 'hle/coreinit_misc.cpp').read_text()
        language = core[core.index('static uint32_t console_language() {'):core.index('HLE(coreinit, OSReport)')]
        harness = r'''
#include <cstdlib>
#include <fstream>
#include <map>
#include <mutex>
#include <string>
#include <iostream>
#include <cstdint>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
namespace host { std::string config_dir() { return "."; } }
std::mutex g_mu;
std::map<std::string, std::string> g_values;
bool g_loaded = false;
namespace hostui {
''' + loader + getter + r'''
}
// Disc-pack availability is outside this settings-parser test.
namespace game_lang {
constexpr int kLanguages = 12;
int usable(int v) { return v; }
void set_started(int) {}
const char* name(int) { return "test"; }
std::string region() { return "test"; }
}
template<class... Args> void test_log(const char*, Args...) {}
#define LOG(...) test_log(__VA_ARGS__)
''' + language + r'''
int main(int argc, char** argv) {
#ifdef _WIN32
    _set_fmode(_O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    std::string value;
    if (argc == 2 && std::string(argv[1]) == "--language") {
        std::cout << console_language();
        return 0;
    }
    if (argc != 2 || !hostui::get(argv[1], value)) return 2;
    std::cout << value;
}
'''
        cpp = cls.root / 'loader.cpp'
        cpp.write_text(harness)
        cls.exe = cls.root / 'loader'
        subprocess.run(shlex.split(os.environ.get('CXX', 'c++')) +
                       ['-std=c++17', '-Wall', '-Wextra', '-Werror', '-pthread',
                        str(cpp), '-o', str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def read(self, data, key, expected):
        settings = self.root / 'settings.ini'
        settings.write_bytes(data)
        env = dict(os.environ, WWHD_SETTINGS=str(settings))
        env.pop('WWHD_LANGUAGE', None)
        result = subprocess.run([str(self.exe), key], env=env, capture_output=True)
        self.assertEqual(result.returncode, 2 if expected is None else 0)
        self.assertEqual(result.stdout, b'' if expected is None else expected)

    def test_lf_and_crlf(self):
        for ending in (b'\n', b'\r\n'):
            for key, value in ((b'language', b'3'), (b'resScale', b'3'),
                               (b'drcMode', b'window'), (b'unknown', b'a=b')):
                with self.subTest(ending=ending, key=key):
                    self.read(ending.join((b'# comment', b'', key+b'='+value, b'')),
                              key.decode(), value)

    def test_boundaries(self):
        for data, key, expected in (
            (b'', 'language', None),
            (b'\r\n# comment\r\nno equals\r\n', 'language', None),
            (b'language=3', 'language', b'3'),
            (b'language=3\nresScale=2\r\nlanguage=5\r\n', 'language', b'5'),
            (b'language=\r\n', 'language', b''),
            (b'language=invalid\r\n', 'language', b'invalid'),
            (b'language=3 \r\n', 'language', b'3 '),
            (b' language=3\r\n', 'language', None),
            (b'unknown = x \r\n', 'unknown ', b' x '),
            (b'language=3\r\r\n', 'language', b'3\r'),
            (b'unknown=a\rb\r\n', 'unknown', b'a\rb'),
        ):
            with self.subTest(data=data):
                self.read(data, key, expected)

    def test_game_language_entry_point(self):
        for ending in (b'\n', b'\r\n'):
            for value, expected in ((b'3', b'3'), (b'0', b'0'), (b'11', b'11'),
                                    (b'12', b'1'), (b'-1', b'1'), (b'no', b'1'),
                                    (b'3 ', b'1'), (b'3x', b'1'), (b'', b'1')):
                with self.subTest(ending=ending, value=value):
                    self.read(b'language=' + value + ending, '--language', expected)


if __name__ == '__main__':
    unittest.main()
