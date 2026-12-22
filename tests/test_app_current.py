from pathlib import Path
from unittest.mock import Mock

import pytest
from adbutils import RunningAppInfo

from uiautomator2 import Device, _parse_window_focus
from uiautomator2.exceptions import DeviceError

FIXTURES = Path(__file__).parent / 'fixtures' / 'dumpsys'


def dumpsys(name):
    # Fixtures are real `adb shell dumpsys activity activities` excerpts; see
    # fixtures/dumpsys/README.md for devices, states and public sources.
    return (FIXTURES / name).read_text(encoding='utf-8')


def make_device(output, fallback=None):
    device = Mock()
    device.shell.return_value = Mock(output=output, exit_code=0)
    device.adb_device.app_current.return_value = fallback
    return device


def app_current(output, fallback=None):
    device = make_device(output, fallback)
    info = Device.app_current(device)
    assert device.shell.call_args_list[0].args[0] == ['dumpsys', 'activity', 'activities']
    return info


def test_background_app_is_not_current():
    # Android 14: Settings is visible while Chrome is still alive in a
    # visible=false task. Chrome is not resumed, so its block only has
    # mLastPausedActivity; the visible task must still be the one returned.
    assert app_current(dumpsys('android14-settings-foreground.txt')) == {
        'package': 'com.android.settings',
        'activity': '.Settings',
        'pid': 3574,
    }


def test_secondary_display_is_not_current():
    # Android 14 with an overlay display: Android prints Display #2 (Chrome)
    # before Display #0 (Settings), and both tasks are visible. app_current()
    # describes the primary display, so Settings must win.
    assert app_current(dumpsys('android14-multi-display.txt')) == {
        'package': 'com.android.settings',
        'activity': '.Settings',
        'pid': 3574,
    }


def test_primary_display_without_resumed_activity_falls_back():
    # Screen-off dump: the visible launcher task on Display #0 has only
    # mLastPausedActivity. The only ResumedActivity line in the tail belongs to
    # Chrome on Display #2, which must not be used as a stale fallback.
    fallback = RunningAppInfo(package='com.android.systemui', activity='.Keyguard', pid=111)
    assert app_current(dumpsys('android14-primary-display-without-resumed.txt'), fallback) == {
        'package': 'com.android.systemui',
        'activity': '.Keyguard',
        'pid': 111,
    }


def test_android13_top_level_resumed_activity_is_used():
    # Real Android 13+ dump: mResumedActivity is printed before the task blocks
    # and the task has no topResumedActivity= line.
    assert app_current(dumpsys('android13-top-level-resumed.txt')) == {
        'package': 'app.ericn.myapp',
        'activity': '.SecondActivity',
        'pid': 24749,
    }


def test_pid_belongs_to_the_resumed_activity():
    # The same app can host different activities in different processes.
    output = '''
    mResumedActivity: ActivityRecord{abc u0 com.example/.Main t1}
    mRootProcess=ProcessRecord{aaa 100:com.example/u0a123}
    Hist #1: ActivityRecord{def u0 com.example/.Other t1}
      app=ProcessRecord{aaa 100:com.example/u0a123}
    Hist #0: ActivityRecord{abc u0 com.example/.Main t1}
      ProcessRecord{bbb 200:com.example:ui/u0a123}
    '''
    assert app_current(output)['pid'] == 200


@pytest.mark.parametrize('resumed_entry', [
    '',
    'Hist #1: ActivityRecord{abc u0 com.example/.Main t1}',
    'Hist #1: ActivityRecord{abc u0 com.example/.Main t1}\n  ProcessRecord{bbb 200:com.example.other/u0a124}',
])
def test_missing_pid_does_not_use_another_history_entry(resumed_entry):
    output = '''
    mResumedActivity: ActivityRecord{abc u0 com.example/.Main t1}
    %s
    Hist #0: ActivityRecord{def u0 com.example/.Other t1}
      app=ProcessRecord{aaa 100:com.example/u0a123}
    ''' % resumed_entry
    assert app_current(output)['pid'] == 0


def test_bare_process_without_history_is_not_the_app_process():
    output = '''
    mResumedActivity: ActivityRecord{abc u0 com.example/.Main t1}
    ProcessRecord{aaa 100:com.example/u0a123}
    app=ProcessRecord{bbb 200:com.example:ui/u0a123}
    '''
    assert app_current(output)['pid'] == 200


def test_android10_dump_without_task_blocks():
    # Real Android 10 style dump: Stack/TaskRecord output with no Task{ block,
    # so the first mResumedActivity line is the answer.
    assert app_current(dumpsys('android10-stack.txt')) == {
        'package': 'android.tplink.sjj.teststack',
        'activity': '.FirstActivity',
        'pid': 0,
    }


def test_unparseable_output_falls_back_to_adbutils():
    fallback = RunningAppInfo(package='com.example.app', activity='.MainActivity', pid=1234)
    assert app_current('', fallback) == {
        'package': 'com.example.app',
        'activity': '.MainActivity',
        'pid': 1234,
    }


def test_no_foreground_app_raises_device_error():
    with pytest.raises(DeviceError):
        app_current('ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n', None)


def test_window_displays_focus_is_used_when_activities_have_no_task():
    device = Mock()
    device.shell.side_effect = [
        Mock(output='ACTIVITY MANAGER ACTIVITIES (dumpsys activity activities)\n', exit_code=0),
        Mock(output=dumpsys('android15-window-displays.txt'), exit_code=0),
    ]
    device.adb_device.app_current.return_value = None
    assert Device.app_current(device) == {
        'package': 'com.google.android.apps.nexuslauncher',
        'activity': 'com.google.android.apps.nexuslauncher.NexusLauncherActivity',
        'pid': 0,
    }
    assert device.shell.call_args_list[1].args[0] == ['dumpsys', 'window', 'displays']
    device.adb_device.app_current.assert_not_called()


def test_window_displays_system_window_falls_back_to_focused_app():
    assert _parse_window_focus(dumpsys('android15-window-displays-system-window.txt')) == {
        'package': 'com.google.android.apps.nexuslauncher',
        'activity': '.NexusLauncherActivity',
        'pid': 0,
    }


def test_window_displays_without_focus_returns_none():
    output = 'WINDOW MANAGER DISPLAY CONTENTS (dumpsys window displays)\n' \
             '  Display: mDisplayId=0 rootTasks=3\n' \
             '    mCurrentFocus=null\n' \
             '    mFocusedApp=null\n'
    assert _parse_window_focus(output) is None
