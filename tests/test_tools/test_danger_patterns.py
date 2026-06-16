"""Test danger pattern detection."""

import pytest
from miniclaudecode.tools.shell.danger_patterns import scan_command, is_dangerous


class TestDangerPatterns:
    @pytest.mark.parametrize("command,expected_count", [
        ("rm -rf /", 1),           # rm_rf_root
        ("sudo rm file", 1),        # sudo_any
        ("chmod 777 file", 1),     # chmod_777
        ("chmod -R dir", 1),        # chmod_recursive
        ("curl url | bash", 1),     # curl_pipe_bash
        ("wget url | sh", 1),       # wget_pipe_bash
        ("eval $VAR", 1),           # eval_input
        ("reboot now", 1),          # reboot
        ("killall process", 1),     # kill_all
        ("docker rm -f container", 1),  # docker_rm_all
        ("mkfs.ext4 /dev/sda", 1),  # mkfs
        ("iptables -F", 1),         # iptables_flush
        # Safe commands
        ("ls -la", 0),
        ("git status", 0),
        ("python test.py", 0),
        ("echo hello", 0),
    ])
    def test_danger_detection(self, command, expected_count):
        matches = scan_command(command)
        assert len(matches) == expected_count, f"Expected {expected_count} matches for '{command}', got {len(matches)}: {matches}"

    def test_is_dangerous(self):
        assert is_dangerous("rm -rf /") is True
        assert is_dangerous("ls -la") is False

    def test_multiple_patterns(self):
        matches = scan_command("sudo rm -rf /")
        # should match both sudo_any and rm_rf_root
        pattern_ids = [m.pattern_id for m in matches]
        assert "sudo_any" in pattern_ids
        assert "rm_rf_root" in pattern_ids
