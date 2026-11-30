package com.axx.mobile;

/** Keyboard keys for the home screen: editing keys, arrows, Windows and space. */
public class AxxKeyboardWidget extends AxxRemoteWidget {
    @Override int layout() { return R.layout.axx_remote_keys_widget; }
    @Override int codeBase() { return 200; }
    @Override int[] ids() {
        return new int[]{R.id.key_esc, R.id.key_tab, R.id.key_backspace, R.id.key_enter, R.id.key_left, R.id.key_up, R.id.key_down, R.id.key_right, R.id.key_win, R.id.key_space, R.id.key_delete};
    }
    @Override String[] ops() {
        return new String[]{"key:Escape", "key:Tab", "key:Backspace", "key:Enter", "key:ArrowLeft", "key:ArrowUp", "key:ArrowDown", "key:ArrowRight", "key:Meta", "key:Space", "key:Delete"};
    }
}
