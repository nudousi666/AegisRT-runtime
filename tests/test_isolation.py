import os
import unittest

from agentrt.isolation import CgroupIsolation


class IsolationTests(unittest.TestCase):
    def test_non_linux_host_is_a_safe_noop(self):
        isolation = CgroupIsolation()
        if os.name != "posix":
            self.assertFalse(isolation.enabled)
            self.assertFalse(isolation.attach(os.getpid(), "task-1"))
            isolation.cleanup("task-1")


if __name__ == "__main__":
    unittest.main()
