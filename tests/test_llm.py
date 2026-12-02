import unittest

from agentrt.llm import MockLLM


class MockLLMTests(unittest.TestCase):
    def test_default_output_is_hello(self):
        llm = MockLLM(delay_seconds=0)

        self.assertEqual(llm.generate(""), "hello")

    def test_output_is_deterministic(self):
        llm = MockLLM(delay_seconds=0)

        first = llm.generate("review auth module")
        second = llm.generate("review auth module")

        self.assertEqual(first, second)
        self.assertEqual(first, "review auth module")

    def test_non_string_prompt_is_rejected(self):
        llm = MockLLM(delay_seconds=0)

        with self.assertRaises(TypeError):
            llm.generate({"not": "text"})


if __name__ == "__main__":
    unittest.main()
