// Clean-room AppKit runtime fix for Weather.app full-screen titlebar gray bar.
// Loaded into AppKitPlugin.bundle via LC_LOAD_DYLIB.

#import <AppKit/AppKit.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/message.h>
#import <objc/runtime.h>

static BOOL gDebugEnabled = NO;

#define WFXLog(fmt, ...)                                                       \
    do {                                                                       \
        if (gDebugEnabled) {                                                   \
            NSLog(@"[WeatherFullscreenFix] " fmt, ##__VA_ARGS__);              \
        }                                                                      \
    } while (0)

static BOOL wfx_isMainWeatherWindow(NSWindow *window) {
    if (!window) {
        return NO;
    }
    if ([window isKindOfClass:[NSPanel class]]) {
        return NO;
    }
    NSString *clsName = NSStringFromClass([window class]);
    if ([clsName containsString:@"MenuStyleWindow"] ||
        [clsName containsString:@"Popover"] ||
        [clsName containsString:@"StatusBar"]) {
        return NO;
    }
    return ([window styleMask] & NSWindowStyleMaskTitled) != 0;
}

static void wfx_dumpViewTree(NSView *view, NSInteger depth) {
    if (!gDebugEnabled || !view || depth > 5) {
        return;
    }
    NSMutableString *indent = [NSMutableString string];
    for (NSInteger i = 0; i < depth; i++) {
        [indent appendString:@"  "];
    }
    WFXLog(@"%@%@ frame=%@ alpha=%.2f hidden=%d layerBg=%@",
           indent,
           NSStringFromClass([view class]),
           NSStringFromRect(view.frame),
           view.alphaValue,
           view.isHidden,
           view.layer.backgroundColor ? @"set" : @"nil");
    for (NSView *sub in view.subviews) {
        wfx_dumpViewTree(sub, depth + 1);
    }
}

static void wfx_clearBackdropSubviews(NSView *rootView, NSInteger depth) {
    if (!rootView || depth > 4) {
        return;
    }
    NSString *clsName = NSStringFromClass([rootView class]);

    // Never hide interactive controls or toolbar item viewers.
    if ([rootView isKindOfClass:[NSControl class]] ||
        [clsName containsString:@"ToolbarItemViewer"] ||
        [clsName containsString:@"ThemeWidget"] ||
        [clsName containsString:@"Button"]) {
        return;
    }

    if ([rootView isKindOfClass:[NSVisualEffectView class]]) {
        SEL setClearSel = NSSelectorFromString(@"_setClear:");
        if ([rootView respondsToSelector:setClearSel]) {
            ((void (*)(id, SEL, BOOL))objc_msgSend)(rootView, setClearSel, YES);
            WFXLog(@"Cleared NSVisualEffectView %@ via _setClear:", clsName);
        }
        NSVisualEffectView *vev = (NSVisualEffectView *)rootView;
        vev.state = NSVisualEffectStateInactive;
    } else if ([clsName containsString:@"TitlebarBackground"] ||
               [clsName containsString:@"TitlebarSeparator"] ||
               [clsName containsString:@"_NSBackdropView"] ||
               [clsName containsString:@"TitlebarDecoration"] ||
               [clsName containsString:@"NSScrollPocket"] ||
               [clsName containsString:@"PocketBlur"] ||
               [clsName containsString:@"HardPocketView"]) {
        rootView.alphaValue = 0.0;
        if (rootView.layer) {
            rootView.layer.backgroundColor = [NSColor clearColor].CGColor;
        }
        WFXLog(@"Neutralized backdrop view %@", clsName);
    }

    for (NSView *sub in [rootView.subviews copy]) {
        wfx_clearBackdropSubviews(sub, depth + 1);
    }
}

static void wfx_applyTransparentFullscreenTitlebar(NSWindow *window, NSString *reason) {
    if (!window) {
        return;
    }
    NSString *clsName = NSStringFromClass([window class]);
    BOOL isFullscreenContainer =
        [clsName containsString:@"ToolbarFullScreenWindow"] ||
        [clsName containsString:@"FullScreenToolbar"];
    if (!isFullscreenContainer && !wfx_isMainWeatherWindow(window)) {
        return;
    }

    BOOL isFullscreen = ([window styleMask] & NSWindowStyleMaskFullScreen) != 0 || isFullscreenContainer;

    SEL setTransparentFullscreenSel = NSSelectorFromString(@"setTitlebarAppearsTransparentWhenFullscreen:");
    if ([window respondsToSelector:setTransparentFullscreenSel]) {
        ((void (*)(id, SEL, BOOL))objc_msgSend)(window, setTransparentFullscreenSel, YES);
    }

    if (isFullscreen || window.titleVisibility == NSWindowTitleHidden) {
        window.titlebarAppearsTransparent = YES;
        if (isFullscreen && window.titleVisibility != NSWindowTitleHidden) {
            window.titleVisibility = NSWindowTitleHidden;
        }
    }

    // Force a vibrant dark appearance on the titlebar container when in fullscreen
    // so controls stay legible over the weather sky without needing a gray bar.
    NSView *themeFrame = window.contentView.superview;
    if (themeFrame) {
        for (NSView *sub in [themeFrame.subviews copy]) {
            NSString *subCls = NSStringFromClass([sub class]);
            if ([subCls isEqualToString:@"NSTitlebarContainerView"] ||
                [subCls containsString:@"TitlebarContainer"]) {
                if (isFullscreen) {
                    NSAppearance *dark = [NSAppearance appearanceNamed:NSAppearanceNameVibrantDark];
                    if (dark) {
                        sub.appearance = dark;
                    }
                    if (sub.layer) {
                        sub.layer.backgroundColor = [NSColor clearColor].CGColor;
                    }
                    wfx_clearBackdropSubviews(sub, 0);
                }
                if (gDebugEnabled) {
                    WFXLog(@"%@ (%@) fullscreen=%d transparent=%d",
                           clsName, reason, isFullscreen, window.titlebarAppearsTransparent);
                    wfx_dumpViewTree(sub, 0);
                }
            }
        }
    }
}

static void wfx_applyToAllWindows(NSString *reason) {
    if (!NSApp) {
        return;
    }
    for (NSWindow *win in [NSApp.windows copy]) {
        wfx_applyTransparentFullscreenTitlebar(win, reason);
    }
}

static IMP gOrigHideTitleIMP = NULL;
static void wfx_hookedHideTitle(id self, SEL _cmd) {
    if (gOrigHideTitleIMP) {
        ((void (*)(id, SEL))gOrigHideTitleIMP)(self, _cmd);
    }
    wfx_applyToAllWindows(@"ToolbarUI.hideTitle");
}

static IMP gOrigSetTitlebarTransparentIMP = NULL;
static void wfx_hookedSetTitlebarAppearsTransparent(NSWindow *self, SEL _cmd, BOOL flag) {
    BOOL effective = flag;
    if (!flag && (([self styleMask] & NSWindowStyleMaskFullScreen) != 0) && wfx_isMainWeatherWindow(self)) {
        effective = YES;
    }
    if (gOrigSetTitlebarTransparentIMP) {
        ((void (*)(id, SEL, BOOL))gOrigSetTitlebarTransparentIMP)(self, _cmd, effective);
    }
    SEL setTransparentFullscreenSel = NSSelectorFromString(@"setTitlebarAppearsTransparentWhenFullscreen:");
    if (wfx_isMainWeatherWindow(self) && [self respondsToSelector:setTransparentFullscreenSel]) {
        ((void (*)(id, SEL, BOOL))objc_msgSend)(self, setTransparentFullscreenSel, YES);
    }
}

static void wfx_installHooks(void) {
    static dispatch_once_t onceToken;
    dispatch_once(&onceToken, ^{
        Method origSetTrans = class_getInstanceMethod(
            [NSWindow class],
            @selector(setTitlebarAppearsTransparent:)
        );
        if (origSetTrans) {
            gOrigSetTitlebarTransparentIMP = method_setImplementation(
                origSetTrans,
                (IMP)wfx_hookedSetTitlebarAppearsTransparent
            );
        }

        Class toolbarUIClass = NSClassFromString(@"_TtC12AppKitPlugin9ToolbarUI");
        if (toolbarUIClass) {
            Method origHide = class_getInstanceMethod(toolbarUIClass, NSSelectorFromString(@"hideTitle"));
            if (origHide) {
                gOrigHideTitleIMP = method_setImplementation(origHide, (IMP)wfx_hookedHideTitle);
            }
        }

        NSNotificationCenter *nc = [NSNotificationCenter defaultCenter];
        NSArray<NSNotificationName> *names = @[
            NSApplicationDidFinishLaunchingNotification,
            NSWindowDidBecomeKeyNotification,
            NSWindowWillEnterFullScreenNotification,
            NSWindowDidEnterFullScreenNotification,
            NSWindowDidExitFullScreenNotification,
            NSWindowDidResizeNotification,
        ];
        for (NSNotificationName name in names) {
            [nc addObserverForName:name
                            object:nil
                             queue:[NSOperationQueue mainQueue]
                        usingBlock:^(NSNotification *note) {
                if ([note.object isKindOfClass:[NSWindow class]]) {
                    wfx_applyTransparentFullscreenTitlebar((NSWindow *)note.object, name);
                } else {
                    wfx_applyToAllWindows(name);
                }
            }];
        }

        dispatch_async(dispatch_get_main_queue(), ^{
            wfx_applyToAllWindows(@"startup");
        });
    });
}

__attribute__((constructor))
static void wfx_init(void) {
    const char *dbg = getenv("WEATHER_FIX_DEBUG");
    gDebugEnabled = (dbg != NULL && dbg[0] != '\0' && dbg[0] != '0');
    WFXLog(@"Loaded WeatherFullscreenFix dylib");
    wfx_installHooks();
}
