"""Embed each text once. OASIS re-embeds every post and user profile before every Twitter round."""

import torch


def cache_post_vectors(embed):
    """Wrap OASIS generate_post_vector so that only unseen texts reach the model."""
    seen = {}

    def cached(model, tokenizer, texts, batch_size):
        new = list(dict.fromkeys(t for t in texts if t not in seen))
        if new:
            seen.update(zip(new, embed(model, tokenizer, new, batch_size)))
        return torch.stack([seen[t] for t in texts])

    return cached


def install():
    """Patch the name that the OASIS recommender calls."""
    from oasis.social_platform import recsys

    recsys.generate_post_vector = cache_post_vectors(recsys.generate_post_vector)
