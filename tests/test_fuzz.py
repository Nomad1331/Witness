from __future__ import annotations

import os
import random
import unittest

from witness.automata import compile_ast
from witness.errors import PatternError, ResourceLimit
from witness.limits import Limits
from witness.parser import parse


def _iterations(full: int, smoke: int) -> int:
    """Default runs keep a deterministic smoke slice; opt in to the full loop."""

    return full if os.environ.get("WITNESS_FULL_FUZZ") == "1" else smoke


class MalformedInputFuzzTests(unittest.TestCase):
    def test_random_ascii_noise_never_escapes_the_error_contract(self):
        rng = random.Random(1301)
        alphabet = "abAB01[](){}|*+?.-^$\\:,_ \t\n\r\x00é"
        accepted = 0
        rejected = 0
        resource = 0
        for _ in range(_iterations(3000, 250)):
            text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 41)))
            try:
                node = parse(text)
            except PatternError:
                rejected += 1
            except ResourceLimit:
                resource += 1
            except Exception as error:  # pragma: no cover - failure reporting
                self.fail(f"unexpected {type(error).__name__} for {text!r}: {error}")
            else:
                accepted += 1
                try:
                    compile_ast(node, Limits(max_nfa_states=256))
                except ResourceLimit:
                    resource += 1
                except Exception as error:  # pragma: no cover - failure reporting
                    self.fail(f"compile crashed for accepted text {text!r}: {error!r}")
        self.assertGreater(accepted, 0, "fuzzer generated no accepted patterns")
        self.assertGreater(rejected, 0, "fuzzer generated no rejected patterns")

    def test_mutations_of_valid_patterns_keep_typed_failures(self):
        rng = random.Random(9137)
        seeds = (
            "a{2,3}",
            "(a|b)*a?[ab]+",
            "(?:(?:a|bb){1,2})?",
            "[a-z0-9_]+\\x00?",
            "(a?)*b{0,2}",
        )
        noise = "[]{}()|*+?\\.-^$0129az\x00"
        outcomes = {"accepted": 0, "rejected": 0}
        for _ in range(_iterations(1500, 125)):
            text = rng.choice(seeds)
            operation = rng.randrange(3)
            position = rng.randrange(0, len(text) + 1)
            if operation == 0 and text:
                text = text[:position] + text[position + 1 :]
            elif operation == 1:
                text = text[:position] + rng.choice(noise) + text[position:]
            elif text:
                replacement_position = min(position, len(text) - 1)
                text = text[:replacement_position] + rng.choice(noise) + text[replacement_position + 1 :]
            try:
                node = parse(text)
            except PatternError:
                outcomes["rejected"] += 1
            except ResourceLimit:
                pass
            except Exception as error:  # pragma: no cover - failure reporting
                self.fail(f"unexpected {type(error).__name__} for mutated text {text!r}: {error}")
            else:
                outcomes["accepted"] += 1
                try:
                    compile_ast(node, Limits(max_nfa_states=128, max_dfa_states=128))
                except ResourceLimit:
                    pass
                except Exception as error:  # pragma: no cover - failure reporting
                    self.fail(f"compile crashed for mutated text {text!r}: {error!r}")
        self.assertGreater(outcomes["accepted"], 0)
        self.assertGreater(outcomes["rejected"], 0)


if __name__ == "__main__":
    unittest.main()
