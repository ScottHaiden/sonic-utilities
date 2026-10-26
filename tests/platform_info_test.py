import unittest
from unittest import mock
from functools import partial
import io
import importlib
import os
import sys
import yaml  # For YAMLError

test_path = os.path.dirname(os.path.abspath(__file__))
sonic_utilities_path = os.path.dirname(test_path)
utils_path = os.path.join(sonic_utilities_path, 'utilities_common')
sys.path.insert(0, utils_path)

import platform_info

#TODO: obfuscate these test files before upstreaming
switch_linux_files= {
    '/lib/google/gpins_version.yml': '''\
build_version: gpins_daily_20250428_09_RC00
asic_type: broadcom
commit_id: 752326911
container_base: /bigstore/gpins-artifacts/kokoro/prod/gpins/sonic-buildimage/gcp_ubuntu/sonic_containers/latest
build_date: Mon Apr 28 09:02:53 PDT 2025
built_by: Rapid
kernel: 6.1.55-planetbde
''',
}

sonic_files = {
'/etc/os-release': '''\
PRETTY_NAME="Debian GNU/Linux 11 (bullseye)"
NAME="Debian GNU/Linux"
VERSION_ID="11"
VERSION="11 (bullseye)"
VERSION_CODENAME=bullseye
ID=debian
HOME_URL="https://www.debian.org/"
SUPPORT_URL="https://www.debian.org/support"
BUG_REPORT_URL="https://bugs.debian.org/"
''',

    '/etc/sonic/sonic_version.yml': '''\
---
build_version: 'HEAD.gpins_sonic-buildimage_gcp_ubuntu_continuous_cisco_1384-48941a91'
debian_version: '11.11'
kernel_version: '5.10.0-30-2-amd64'
asic_type: cisco-8000
asic_subtype: 'cisco-8000'
commit_id: '48941a91'
branch: 'HEAD'
release: '202305'
build_date: Tue Apr 29 15:23:50 UTC 2025
build_number: gpins/sonic-buildimage/gcp_ubuntu/continuous_cisco/1384
built_by: kbuilder@kokoro-gcp-ubuntu-prod-63927990
libswsscommon: 1.0.0
sonic_utilities: 1.2.0
sonic_os_version: 11
env_type: sonic
''',
}

sonic_files_without_env_type = {
'/etc/os-release': '''\
PRETTY_NAME="Debian GNU/Linux 11 (bullseye)"
NAME="Debian GNU/Linux"
VERSION_ID="11"
VERSION="11 (bullseye)"
VERSION_CODENAME=bullseye
ID=debian
HOME_URL="https://www.debian.org/"
SUPPORT_URL="https://www.debian.org/support"
BUG_REPORT_URL="https://bugs.debian.org/"
''',

    '/etc/sonic/sonic_version.yml': '''\
---
build_version: 'HEAD.gpins_sonic-buildimage_gcp_ubuntu_continuous_cisco_1384-48941a91'
debian_version: '11.11'
kernel_version: '5.10.0-30-2-amd64'
asic_type: cisco-8000
asic_subtype: 'cisco-8000'
commit_id: '48941a91'
branch: 'HEAD'
release: '202305'
build_date: Tue Apr 29 15:23:50 UTC 2025
build_number: gpins/sonic-buildimage/gcp_ubuntu/continuous_cisco/1384
built_by: kbuilder@kokoro-gcp-ubuntu-prod-63927990
libswsscommon: 1.0.0
sonic_utilities: 1.2.0
sonic_os_version: 11
''',
}

sonie_files = {
'/etc/os-release': '''\
PRETTY_NAME="Debian GNU/Linux 11 (bullseye)"
NAME="Debian GNU/Linux"
VERSION_ID="11"
VERSION="11 (bullseye)"
VERSION_CODENAME=bullseye
ID=debian
HOME_URL="https://www.debian.org/"
SUPPORT_URL="https://www.debian.org/support"
BUG_REPORT_URL="https://bugs.debian.org/"
''',

    '/etc/sonic/sonic_version.yml': '''\
---
build_version: 'HEAD.gpins_sonic-buildimage_gcp_ubuntu_continuous_cisco_1384-48941a91'
debian_version: '11.11'
kernel_version: '5.10.0-30-2-amd64'
asic_type: cisco-8000
asic_subtype: 'cisco-8000'
commit_id: '48941a91'
branch: 'HEAD'
release: '202305'
build_date: Tue Apr 29 15:23:50 UTC 2025
build_number: gpins/sonic-buildimage/gcp_ubuntu/continuous_cisco/1384
built_by: kbuilder@kokoro-gcp-ubuntu-prod-63927990
libswsscommon: 1.0.0
sonic_utilities: 1.2.0
sonic_os_version: 11
env_type: 'sonie'
''',
}

def mock_open_with_files(filename, mode, files={}):
    if mode != 'r':
        raise RuntimeError(f'Tried to open {filename} with mode {mode}')

    if filename in files:
        return io.StringIO(files[filename])
    raise RuntimeError(f'File not found: {filename}')

def mock_is_file_with_files(filename, files={}):
    return filename in files

class TestPlatformInfo(unittest.TestCase):

    def setUp(self):
        # Reset the global _platform before each test to ensure isolation
        platform_info._platform = None

        # Mock logging to prevent console output during tests and allow assertions
        self.mock_logger_error = mock.patch.object(platform_info.logger, 'error').start()
        self.mock_exists = mock.patch('platform_info.os.path.exists', return_value=False).start()
        self.mock_ismount = mock.patch('platform_info.os.path.ismount', return_value=False).start()
        self.addCleanup(mock.patch.stopall)

        self.mock_open_files = mock.mock_open()

    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_read_yaml_file_success(self, mock_file_open):
        yaml_content = "key: value\nasic_type: test_asic"
        mock_file_open.return_value = io.StringIO(yaml_content)

        data = platform_info._read_yaml_file('dummy_path.yml')
        expected_data = {'key': 'value', 'asic_type': 'test_asic'}
        self.assertEqual(data, expected_data)
        mock_file_open.assert_called_once_with('dummy_path.yml', 'r')

    @mock.patch('builtins.open', new_callable=mock.mock_open)
    @mock.patch('platform_info.yaml.safe_load') # Mock safe_load directly for error
    def test_read_yaml_file_yaml_error(self, mock_safe_load, mock_file_open):
        mock_file_open.return_value.read.return_value = "invalid: yaml:"
        mock_safe_load.side_effect = yaml.YAMLError("Test YAML parsing failed")

        data = platform_info._read_yaml_file('dummy_error_path.yml')

        self.assertEqual(data, {})
        self.mock_logger_error.assert_called_once()

        log_message = self.mock_logger_error.call_args[0][0]
        self.assertIn("Error parsing dummy_error_path.yml", log_message)
        self.assertIn("Test YAML parsing failed", log_message)


    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_read_os_version_file_success(self, mock_file_open):
        os_release_content = 'NAME="Debian GNU/Linux"\nVERSION="11 (bullseye)"'
        mock_file_open.return_value = io.StringIO(os_release_content)

        data = platform_info._read_os_version_file('dummy_os_release')
        expected_data = {'NAME': 'Debian GNU/Linux', 'VERSION': '11 (bullseye)'}
        self.assertEqual(data, expected_data)
        mock_file_open.assert_called_once_with('dummy_os_release', 'r')


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_get_platform_with_sonic(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files)
        pltfm_info = platform_info.get_platform_info()
        self.assertEqual(pltfm_info['os'], 'Debian GNU/Linux')
        self.assertFalse(pltfm_info['is_switch_linux'])
        self.assertTrue(pltfm_info['is_debian'])
        self.assertFalse(pltfm_info['is_multipart'])
        self.assertEqual(pltfm_info['asic_type'], 'cisco-8000')
        self.assertEqual(pltfm_info['env_type'], 'sonic')
        self.assertEqual(platform_info.get_platform_asic(), 'cisco-8000')
        self.assertEqual(platform_info.get_sonic_env_type(), 'sonic')
        self.assertTrue(platform_info.is_debian())
        self.assertFalse(platform_info.is_switch_linux())
        self.assertFalse(platform_info.is_multipart())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_get_platform_with_sonic_without_env_type(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files_without_env_type)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files_without_env_type)
        pltfm_info = platform_info.get_platform_info()
        self.assertEqual(pltfm_info['os'], 'Debian GNU/Linux')
        self.assertFalse(pltfm_info['is_switch_linux'])
        self.assertTrue(pltfm_info['is_debian'])
        self.assertEqual(pltfm_info['asic_type'], 'cisco-8000')
        self.assertIsNone(pltfm_info['env_type'])
        self.assertEqual(platform_info.get_platform_asic(), 'cisco-8000')
        self.assertIsNone(platform_info.get_sonic_env_type())
        self.assertTrue(platform_info.is_debian())
        self.assertFalse(platform_info.is_switch_linux())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_get_platform_with_sonie(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonie_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonie_files)
        pltfm_info = platform_info.get_platform_info()
        self.assertEqual(pltfm_info['os'], 'Debian GNU/Linux')
        self.assertFalse(pltfm_info['is_switch_linux'])
        self.assertTrue(pltfm_info['is_debian'])
        self.assertEqual(pltfm_info['asic_type'], 'cisco-8000')
        self.assertEqual(pltfm_info['env_type'], 'sonie')
        self.assertEqual(platform_info.get_platform_asic(), 'cisco-8000')
        self.assertEqual(platform_info.get_sonic_env_type(), 'sonie')
        self.assertTrue(platform_info.is_debian())
        self.assertFalse(platform_info.is_switch_linux())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_get_platform_with_debian_without_sonic_version(self, mock_file_open, mock_isfile):
        debian_only_files = {
            '/etc/os-release': sonic_files['/etc/os-release'],
        }
        mock_file_open.side_effect = partial(mock_open_with_files, files=debian_only_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=debian_only_files)
        pltfm_info = platform_info.get_platform_info()
        self.assertEqual(pltfm_info['os'], 'Debian GNU/Linux')
        self.assertFalse(pltfm_info['is_switch_linux'])
        self.assertTrue(pltfm_info['is_debian'])
        self.assertIsNone(pltfm_info['asic_type'])
        self.assertIsNone(pltfm_info['env_type'])
        self.assertIsNone(platform_info.get_platform_asic())
        self.assertIsNone(platform_info.get_sonic_env_type())
        self.assertTrue(platform_info.is_debian())
        self.assertFalse(platform_info.is_switch_linux())


    # Internal google test
    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_get_platform_with_switch_linux(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=switch_linux_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=switch_linux_files)
        pltfm_info = platform_info.get_platform_info()
        self.assertEqual(pltfm_info['os'], 'Switch Linux')
        self.assertTrue(pltfm_info['is_switch_linux'])
        self.assertFalse(pltfm_info['is_debian'])
        self.assertEqual(pltfm_info['asic_type'], 'broadcom')
        self.assertIsNone(pltfm_info['env_type'])
        self.assertEqual(platform_info.get_platform_asic(), 'broadcom')
        self.assertIsNone(platform_info.get_sonic_env_type())
        self.assertFalse(platform_info.is_debian())
        self.assertTrue(platform_info.is_switch_linux())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_no_files(self, mock_file_open, mock_isfile):
        mock_isfile.return_value = False
        mock_file_open.side_effect = mock_open_with_files

        pltfm_info = platform_info.get_platform_info()

        self.assertIsNone(pltfm_info['os'])
        self.assertFalse(pltfm_info['is_switch_linux'])
        self.assertFalse(pltfm_info['is_debian'])
        self.assertIsNone(pltfm_info['asic_type'])
        self.assertIsNone(pltfm_info['env_type'])
        self.assertIsNone(platform_info.get_platform_asic())
        self.assertIsNone(platform_info.get_sonic_env_type())
        self.assertFalse(platform_info.is_debian())
        self.assertFalse(platform_info.is_switch_linux())

        mock_file_open.assert_not_called()


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_caching_on_module_load(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files)

        self.assertIsNone(platform_info._platform)
        importlib.reload(platform_info)
        mock_file_open.assert_called()
        mock_isfile.assert_called()
        self.assertEqual(platform_info._platform['os'], 'Debian GNU/Linux')
        self.assertEqual(platform_info._platform['asic_type'], 'cisco-8000')
        self.assertEqual(platform_info._platform['env_type'], 'sonic')
        self.assertGreater(mock_isfile.call_count, 0)
        self.assertGreater(mock_file_open.call_count, 0)

        # No file system reads are expected after module is loaded
        mock_file_open.reset_mock()
        mock_isfile.reset_mock()
        platform_info.get_platform_info()
        self.assertEqual(platform_info.get_sonic_env_type(), 'sonic')
        mock_file_open.assert_not_called()
        mock_isfile.assert_not_called()


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_is_multipart_happy_path(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files)
        expected_partlabels = {
            os.path.join('/dev/disk/by-partlabel', label)
            for label in ('ROOT_A', 'LOGS_A', 'CONFIG_A', 'ROOT_B', 'LOGS_B', 'CONFIG_B', 'SHARED')
        }
        expected_mounts = {
            '/host', '/etc/sonic', '/var/log', '/mnt/shared',
            '/mnt/other_host', '/mnt/other_config', '/mnt/other_logs',
        }
        self.mock_exists.side_effect = lambda p: p in expected_partlabels
        self.mock_ismount.side_effect = lambda p: p in expected_mounts

        platform_info_dict = platform_info.get_platform_info()
        self.assertTrue(platform_info_dict['is_multipart'])
        self.assertTrue(platform_info.is_multipart())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_is_multipart_missing_partition(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files)
        incomplete_partlabels = {
            os.path.join('/dev/disk/by-partlabel', label)
            for label in ('ROOT_A', 'LOGS_A', 'CONFIG_A', 'ROOT_B', 'LOGS_B', 'CONFIG_B')
        }
        expected_mounts = {
            '/host', '/etc/sonic', '/var/log', '/mnt/shared',
            '/mnt/other_host', '/mnt/other_config', '/mnt/other_logs',
        }
        self.mock_exists.side_effect = lambda p: p in incomplete_partlabels
        self.mock_ismount.side_effect = lambda p: p in expected_mounts

        platform_info_dict = platform_info.get_platform_info()
        self.assertFalse(platform_info_dict['is_multipart'])
        self.assertFalse(platform_info.is_multipart())


    @mock.patch('platform_info.os.path.isfile')
    @mock.patch('builtins.open', new_callable=mock.mock_open)
    def test_is_multipart_missing_mountpoint(self, mock_file_open, mock_isfile):
        mock_file_open.side_effect = partial(mock_open_with_files, files=sonic_files)
        mock_isfile.side_effect = partial(mock_is_file_with_files, files=sonic_files)
        expected_partlabels = {
            os.path.join('/dev/disk/by-partlabel', label)
            for label in ('ROOT_A', 'LOGS_A', 'CONFIG_A', 'ROOT_B', 'LOGS_B', 'CONFIG_B', 'SHARED')
        }
        incomplete_mounts = {'/host', '/etc/sonic', '/var/log'}
        self.mock_exists.side_effect = lambda p: p in expected_partlabels
        self.mock_ismount.side_effect = lambda p: p in incomplete_mounts

        platform_info_dict = platform_info.get_platform_info()
        self.assertFalse(platform_info_dict['is_multipart'])
        self.assertFalse(platform_info.is_multipart())

if __name__ == '__main__':
    unittest.main(verbosity=2)
