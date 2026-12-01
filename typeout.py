"""把文字直接"打"进当前光标处：不占剪贴板，逐字上屏。

注意：必须用私有事件源并显式清空 flags，否则按住 Fn 时上屏会被 macOS
当成 Fn+A 之类的系统快捷键（表现为焦点跳到访达/程序坞）。
"""
import time
import Quartz

def _source():
    return Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)

def type_text(text, delay=0.004):
    if not text:
        return
    src = _source()
    for i in range(0, len(text), 12):
        chunk = text[i:i+12]
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(src, 0, down)
            Quartz.CGEventSetFlags(ev, 0)
            Quartz.CGEventKeyboardSetUnicodeString(ev, len(chunk), chunk)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(delay)

def backspace(n):
    if not n:
        return
    src = _source()
    for _ in range(n):
        for down in (True, False):
            ev = Quartz.CGEventCreateKeyboardEvent(src, 51, down)
            Quartz.CGEventSetFlags(ev, 0)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)
        time.sleep(0.01)
