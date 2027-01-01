import json
import unittest
from unittest.mock import patch

from app import review_counts
from app.routes import answers, gallery
from app.routes.answers import AnswerRequest


class CounterPipeline:
    def __init__(self, owner):
        self.owner = owner
        self.operations = []

    def hsetnx(self, key, field, value):
        self.operations.append(("hsetnx", key, field, value))

    def set(self, key, value):
        self.operations.append(("set", key, value))

    def hget(self, key, field):
        self.operations.append(("hget", key, field))

    def exec(self):
        results = []
        for operation in self.operations:
            if operation[0] == "hsetnx":
                counts = self.owner.counts.setdefault(operation[1], {})
                if operation[2] in counts:
                    results.append(0)
                else:
                    counts[operation[2]] = str(operation[3])
                    results.append(1)
            elif operation[0] == "set":
                self.owner.values[operation[1]] = operation[2]
                results.append(True)
            else:
                results.append(self.owner.counts.get(operation[1], {}).get(operation[2]))
        return results


class CounterRedis:
    def __init__(self, reviews):
        self.reviews = reviews
        self.counts = {}
        self.values = {}
        self.full_scans = 0

    def get(self, key):
        return self.values.get(key)

    def hget(self, key, field):
        return self.counts.get(key, {}).get(field)

    def lrange(self, _key, _start, _end):
        self.full_scans += 1
        return self.reviews

    def pipeline(self):
        return CounterPipeline(self)


class SequencePipeline:
    def __init__(self, owner):
        self.owner = owner

    def __getattr__(self, _name):
        return lambda *_args, **_kwargs: None

    def exec(self):
        return self.owner.results.pop(0)


class SequenceRedis:
    def __init__(self, results):
        self.results = list(results)
        self.pipeline_calls = 0

    def pipeline(self):
        self.pipeline_calls += 1
        return SequencePipeline(self)


class ResourceOptimizationTests(unittest.TestCase):
    def test_review_count_migration_scans_once_per_group(self):
        reviews = [
            json.dumps({"pseudo": "ana"}),
            json.dumps({"pseudo": "ana"}),
            json.dumps({"pseudo": "bob"}),
        ]
        fake_redis = CounterRedis(reviews)

        with patch.object(review_counts, "redis", fake_redis):
            self.assertEqual(review_counts.ensure_review_count("group:ABC", "ana"), 2)
            self.assertEqual(review_counts.ensure_review_count("group:ABC", "bob"), 1)

        self.assertEqual(fake_redis.full_scans, 1)

    def test_group_answer_uses_indexed_expected_answer(self):
        fake_redis = SequenceRedis([
            [1, "ana,bob", None, None, "Oui"],
            [1, 1.0],
        ])

        with patch.object(answers, "redis", fake_redis), patch.object(answers, "require_session"):
            result = answers.submit_answer(
                AnswerRequest(
                    groupCode="ABCDEF",
                    pseudo="ana",
                    questionId="group_q1",
                    answerText="oui",
                    level="group",
                ),
                None,
            )

        self.assertTrue(result.correct)
        self.assertEqual(result.score, 1)
        self.assertEqual(fake_redis.pipeline_calls, 2)

    def test_gallery_paginates_questions_and_batches_member_answers(self):
        question = {
            "questionId": "q1",
            "author": "ana",
            "question": "Question ?",
            "answer": "Oui",
        }
        reviews = [
            json.dumps({"reviewId": "r1", "pseudo": "ana", "review": "Mot", "imageId": ""}),
            json.dumps({"reviewId": "r2", "pseudo": "bob", "review": "Photo", "imageId": "i1"}),
        ]
        fake_redis = SequenceRedis([
            [
                1,
                {"name": "Groupe", "members": "ana,bob"},
                [],
                0,
                reviews,
                2,
                [json.dumps(question)],
                2,
                {},
                "2",
            ],
            [{"group_q1": "Oui"}, {"group_q1": "non"}],
        ])

        with patch.object(gallery, "redis", fake_redis), patch.object(gallery, "require_session"):
            result = gallery.get_gallery(
                code="ABCDEF",
                pseudo="ana",
                request=None,
                offset=0,
                limit=12,
                reviews_offset=0,
                reviews_limit=50,
                questions_offset=0,
                questions_limit=1,
            )

        self.assertEqual(len(result["reviews"]), 1)
        self.assertTrue(result["hasMoreFriendQuestions"])
        self.assertEqual(
            result["friendQuestions"][0]["responses"],
            [
                {"pseudo": "ana", "answer": "Oui"},
                {"pseudo": "bob", "answer": "non"},
            ],
        )

    def test_gallery_can_skip_reviews_and_questions_for_photo_pages(self):
        fake_redis = SequenceRedis([
            [
                1,
                {"name": "Groupe", "members": "ana"},
                [],
                0,
                "Groupe",
                3,
                "Groupe",
                2,
                {},
                "2",
            ],
        ])

        with patch.object(gallery, "redis", fake_redis), patch.object(gallery, "require_session"):
            result = gallery.get_gallery(
                code="ABCDEF",
                pseudo="ana",
                request=None,
                offset=0,
                limit=12,
                reviews_offset=0,
                reviews_limit=0,
                questions_offset=0,
                questions_limit=0,
            )

        self.assertEqual(result["reviews"], [])
        self.assertTrue(result["hasMoreReviews"])
        self.assertEqual(result["friendQuestions"], [])
        self.assertTrue(result["hasMoreFriendQuestions"])
        self.assertEqual(fake_redis.pipeline_calls, 1)


if __name__ == "__main__":
    unittest.main()
