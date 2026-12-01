#!/usr/bin/env python3
"""语音识别悬浮提示：绿色胶囊 + 麦克风 + 呼吸圆点。

在主线程创建；其他线程通过 set_state() 改状态，内部 NSTimer 负责重绘。
"""
import math, objc
from AppKit import (NSWindow, NSView, NSColor, NSBezierPath, NSFont, NSImage, NSEvent,
                    NSMakeRect, NSWindowStyleMaskBorderless, NSBackingStoreBuffered,
                    NSStatusWindowLevel, NSApplication, NSApplicationActivationPolicyAccessory,
                    NSScreen, NSWindowCollectionBehaviorCanJoinAllSpaces,
                    NSWindowCollectionBehaviorStationary, NSWindowCollectionBehaviorFullScreenAuxiliary,
                    NSImageSymbolConfiguration, NSFontWeightMedium, NSTimer)
from Foundation import NSObject
from AppKit import NSScreenSaverWindowLevel, NSGradient

W, H = 132, 40

class HUDView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(HUDView, self).initWithFrame_(frame)
        self.phase = 0.0
        self.state = "listening"
        return self

    def drawRect_(self, rect):
        b = self.bounds()
        # 胶囊背景：微信品牌绿 #07C160，上亮下深的轻微渐变
        path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(b, H/2, H/2)
        top = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.09, 0.80, 0.42, 0.97)   # 上
        bottom = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.027, 0.757, 0.376, 0.97)  # #07C160
        grad = NSGradient.alloc().initWithStartingColor_endingColor_(top, bottom)
        grad.drawInBezierPath_angle_(path, -90)
        # 麦克风
        cx, cy = b.size.width/2, b.size.height/2
        sym = NSImage.imageWithSystemSymbolName_accessibilityDescription_("mic.fill", None)
        if sym is not None:
            cfg = NSImageSymbolConfiguration.configurationWithPointSize_weight_(14, NSFontWeightMedium)
            img = sym.imageWithSymbolConfiguration_(cfg)
            iw, ih = img.size().width, img.size().height
            NSColor.whiteColor().set()
            img.drawInRect_(NSMakeRect(cx-iw/2, cy-ih/2, iw, ih))
        # 呼吸圆点（三左三右）
        for side in (-1, 1):
            for i in range(3):
                d = 3.8
                gap = 8.5
                x = cx + side * (12.5 + gap*i + d/2) - d/2
                t = self.phase + (i * 0.55) + (0.3 if side > 0 else 0)
                alpha = 0.35 + 0.5 * (0.5 + 0.5*math.sin(t))
                NSColor.colorWithCalibratedWhite_alpha_(1.0, alpha).set()
                p = NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(x, cy-d/2, d, d))
                p.fill()

class HUD(NSObject):
    def init(self):
        self = objc.super(HUD, self).init()
        self.visible = False
        self.want_visible = False
        self.state = "listening"
        self.win = None
        self.view = None
        self.timer = None
        return self

    def setup(self):
        rect = NSMakeRect(0, 0, W, H)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect, NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
        self.win.setOpaque_(False)
        self.win.setBackgroundColor_(NSColor.clearColor())
        self.win.setLevel_(NSScreenSaverWindowLevel)
        self.win.setIgnoresMouseEvents_(True)
        self.win.setHasShadow_(True)
        self.win.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces |
            NSWindowCollectionBehaviorStationary |
            NSWindowCollectionBehaviorFullScreenAuxiliary)
        self.view = HUDView.alloc().initWithFrame_(rect)
        self.win.setContentView_(self.view)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1/30.0, self, "tick:", None, True)

    def tick_(self, timer):
        if self.want_visible and not self.visible:
            self.position()
            self.win.setAlphaValue_(1.0)
            self.win.orderFrontRegardless()
            self.visible = True
        elif not self.want_visible and self.visible:
            self.win.orderOut_(None)
            self.visible = False
        if self.view is not None:
            self.view.phase += 0.16
            self.view.state = self.state
            self.view.setNeedsDisplay_(True)

    def position(self):
        # 跟随鼠标所在屏幕
        p = NSEvent.mouseLocation()
        screen = NSScreen.mainScreen()
        for s in NSScreen.screens():
            f = s.frame()
            if (f.origin.x <= p.x <= f.origin.x + f.size.width and
                    f.origin.y <= p.y <= f.origin.y + f.size.height):
                screen = s
                break
        f = screen.frame()
        x = f.origin.x + (f.size.width - W)/2
        y = f.origin.y + 120
        self.win.setFrameOrigin_((x, y))

    def show(self, state="listening"):
        """线程安全：仅置标记，主线程 tick 执行。"""
        self.state = state
        self.want_visible = True

    def set_state(self, state):
        self.state = state

    def hide(self):
        self.want_visible = False
