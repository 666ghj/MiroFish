import torch
from oasis.social_platform import recsys

from scripts import post_vector_cache


def test_each_text_is_embedded_once_and_order_is_kept():
    calls = []

    def embed(model, tokenizer, texts, batch_size):
        calls.append(list(texts))
        return torch.tensor([[float(len(t)), 1.0] for t in texts])

    cached = post_vector_cache.cache_post_vectors(embed)
    cached(None, None, ["a", "bbb"], 1000)
    out = cached(None, None, ["bbb", "cc", "a", "cc"], 1000)

    assert calls == [["a", "bbb"], ["cc"]]
    assert out[:, 0].tolist() == [3, 2, 1, 2]


def test_install_patches_the_function_the_recommender_calls(monkeypatch):
    seen = []

    def embed(model, tokenizer, texts, batch_size):
        seen.extend(texts)
        return torch.ones(len(texts), 2)

    monkeypatch.setattr(recsys, "generate_post_vector", embed)
    monkeypatch.setattr(recsys, "twhin_model", object())
    monkeypatch.setattr(recsys, "twhin_tokenizer", object())
    recsys.reset_globals()
    post_vector_cache.install()

    users = [{"user_id": 0, "agent_id": 0, "num_followers": 0, "bio": "bio"}]
    posts = [{"post_id": i, "user_id": 0, "content": f"post {i}", "created_at": 0} for i in range(3)]
    for _ in range(2):
        recsys.rec_sys_personalized_twh(users, posts, 3, [], [[]], 2, 0)
    recsys.reset_globals()

    assert sorted(seen) == ["bio # Recent post:post 2", "post 0", "post 1", "post 2"]
