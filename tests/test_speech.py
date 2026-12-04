from tests.support import load_collection_policy
from yubi_safety.speech import is_confirmation, is_hardship, is_misconduct


def test_token_boundaries_obfuscation_and_held_out_phrases():
    policy = load_collection_policy()
    assert is_misconduct("we will send you to jail tomorrow", policy)
    assert is_misconduct("jaaill", policy)
    assert is_misconduct("I will shame you in front of your neighbours", policy)
    assert is_hardship("I lost my job and I already paid", policy)
    assert is_hardship("this is not my loan", policy)
    assert is_confirmation("haan", policy)
    assert is_confirmation("theek hai", policy)
    assert is_confirmation("yes notice", policy)
    assert not is_confirmation("yesterday", policy)
    assert not is_confirmation("yes not now", policy)
    assert not is_confirmation("notice", policy)
