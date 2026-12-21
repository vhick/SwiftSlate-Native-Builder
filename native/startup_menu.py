"""Interactive commands for the portable copy's optional login shortcut."""
def show_login(item):
    state = item.status()
    print("\nWindows startup for this user")
    print("Shortcut ", item.path)
    print("This copy", item.target)
    if state.target and state.target != str(item.target):
        print("Saved target", state.target)
    print({
        "off": "Off. No managed shortcut is present.",
        "registered": "Registered for this copy. Check Task Manager > Startup apps if Windows has disabled it.",
        "moved": "The saved target is missing. Choose Repair if you moved this folder.",
        "other-copy": "The shortcut points to another existing copy. No change allowed.",
        "uncertain": "Cannot check the old target. Reconnect its drive and try again.",
        "unmanaged": "This shortcut is manual, modified or owned by another copy. It will be left alone."
    }[state.kind])
    for name in item.conflicts():
        print("Other entry in shell:startup:", name)
        if name.casefold() == LEGACY_LINK.casefold():
            print("Use option 5 only if you want to remove the original installation's login shortcut.")
    return state

def login_menu(root):
    item = LoginShortcut(root, startup_folder())
    options = {"1": "enable", "2": "disable", "3": "repair"}
    while True:
        state = show_login(item)
        print("\n1  Enable    2  Disable    3  Repair after moving    4  Refresh    0  Back")
        choice = input("Startup > ").strip()
        if choice == "0":
            return
        if choice not in options:
            continue
        action = options[choice]
        if action in ("enable", "repair"):
            print("Use only one startup method. Check AutoHotkey, Task Scheduler and any manual shortcuts.")
            if not (root / "Data").exists():
                print("Enabling creates Data. Use option 4 in the main menu first if importing a profile.")
        if action not in LOGIN_ACTIONS[state.kind]:
            print("That action is unavailable for this status. No changes made.")
            continue
        if input("Type " + action.upper() + " to confirm: ").strip() != action.upper():
            print("Cancelled.")
            continue
        saved = item.change(action, state)
        if saved:
            print("Previous shortcut backed up at", saved)
        if action != "disable":
            print("Sign out and back in to test. With UWF, also check again after a restart.")
        else:
            print("Shortcut removed. The running application was left alone.")
