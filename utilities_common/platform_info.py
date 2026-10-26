import csv
import logging
import os
import yaml

logger = logging.getLogger(__name__)

switch_linux_name = 'Switch Linux'
switch_linux_version_path = '/lib/google/gpins_version.yml'

debian_name = 'Debian GNU/Linux'
debian_version_path = '/etc/os-release'
debian_sonic_version_path = '/etc/sonic/sonic_version.yml'

partlabel_dir = '/dev/disk/by-partlabel'
multipart_partlabels = (
    'ROOT_A',
    'LOGS_A',
    'CONFIG_A',
    'ROOT_B',
    'LOGS_B',
    'CONFIG_B',
    'SHARED',
)
multipart_mountpoints = (
    '/host',
    '/etc/sonic',
    '/var/log',
    '/mnt/shared',
    '/mnt/other_host',
    '/mnt/other_config',
    '/mnt/other_logs',
)

# Use a global to cache platform info, which does not change at runtime
_platform = None

def _read_yaml_file(path):
    with open(path, 'r') as f:
        try:
            data = yaml.safe_load(f)
            return data
        except yaml.YAMLError as e:
            logger.error(f"Error parsing {path}: {e}")
    return {}

def _read_os_version_file(path):
    with open(path, 'r') as f:
        reader = csv.reader(f, delimiter='=', quotechar='"')
        data = dict(reader)
        return data

def _check_is_multipart():
    has_partitions = all(
        os.path.exists(os.path.join(partlabel_dir, label))
        for label in multipart_partlabels
    )
    has_mounts = all(
        os.path.ismount(mountpoint)
        for mountpoint in multipart_mountpoints
    )
    return has_partitions and has_mounts

def _read_platform_info():
    global _platform
    if _platform is not None:
        return _platform

    platform = {
        'os': None,
        'asic_type': None,
        'is_switch_linux': False,
        'is_debian': False,
        'is_multipart': False,
        'env_type': None,
    }

    if os.path.isfile(switch_linux_version_path):
        platform['os'] = switch_linux_name
        switch_linux_data = _read_yaml_file(switch_linux_version_path)
        platform['asic_type'] = switch_linux_data.get('asic_type')
        platform['is_switch_linux'] = True
    elif os.path.isfile(debian_version_path):
        debian_data = _read_os_version_file(debian_version_path)
        os_name = debian_data.get('NAME')
        platform['os'] = os_name
        platform['is_debian'] = debian_name in os_name
        platform['is_multipart'] = _check_is_multipart()
        if os.path.isfile(debian_sonic_version_path):
            sonic_version_data = _read_yaml_file(debian_sonic_version_path)
            platform['asic_type'] = sonic_version_data.get('asic_type')
            platform['env_type'] = sonic_version_data.get('env_type')
        else:
            logger.debug('SONiC version file not found')
    else:
        logger.debug('OS version file not found')

    logger.info(f'Platform info: {platform}')
    # Note: the value of platform is deterministic and simple assignment is threadsafe
    _platform = platform

# Populate the global _platform variable when the module is loaded
_read_platform_info()

def get_platform_info():
    'Return information about the platform, including OS name and switch ASIC type'
    if _platform is None:
        _read_platform_info()
    return _platform

def is_debian():
    'Return True if Debian is detected as the OS'
    return get_platform_info().get('is_debian')

def is_switch_linux():
    'Return True if Switch Linux is detected as the OS'
    return get_platform_info().get('is_switch_linux')

def is_multipart():
    'Return True if the platform uses the multipartition scheme'
    return get_platform_info().get('is_multipart')

def get_platform_asic():
    'Returns the switch ASIC type as a string'
    return get_platform_info().get('asic_type')

def get_sonic_env_type():
    'Returns the env_type on SONIC based platforms (SONIC, SONIE, etc), or None'
    return get_platform_info().get('env_type')

if __name__ == "__main__":
    print(get_platform_info())
