"""
Word co-occurrence MapReduce job (mrjob).

Setup:
    pip install mrjob

Step 1 — export articles:
    python export_articles_jsonl.py

Step 2 — run locally:
    python mapreduce_cooccurrence.py articles.jsonl -o output/cooccurrence/

Step 3 (optional, costs money) — run on EMR:
    python mapreduce_cooccurrence.py \\
        s3://YOUR_BUCKET/raw/guardian/ \\
        --runner emr \\
        --aws-region us-east-1 \\
        -o s3://YOUR_BUCKET/spark-output/cooccurrence/
"""

import json
from mrjob.job import MRJob
from mrjob.step import MRStep

STOPWORDS = {
    "the", "and", "that", "for", "this", "with", "are", "was", "were",
    "have", "had", "has", "been", "will", "would", "could", "should",
    "from", "they", "their", "than", "there", "also", "more", "but",
    "not", "its", "into", "which", "about", "said", "over", "some",
    "after", "under", "while", "when", "where", "what", "who", "how",
    "may", "can", "one", "two", "three", "all", "new", "per", "cent",
    "year", "years", "last", "first", "time", "day", "week", "month",
    "been", "very", "just", "only", "other", "than", "then", "them",
}


class CoOccurrence(MRJob):

    def mapper(self, _, line):
        try:
            data = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            return

        text = data.get("content") or data.get("fields", {}).get("bodyText") or ""
        if not text:
            return

        words = [w.strip(".,!?;:\"'()[]{}") for w in text.lower().split()]
        words = [w for w in words if len(w) > 4 and w not in STOPWORDS and w.isalpha()]

        for i, w1 in enumerate(words):
            for w2 in words[i + 1: i + 6]:  # sliding window of 5
                pair = tuple(sorted([w1, w2]))
                if pair[0] != pair[1]:
                    yield list(pair), 1

    def reducer(self, pair, counts):
        total = sum(counts)
        if total >= 3:  # filter rare pairs to keep output manageable
            yield list(pair), total

    def steps(self):
        return [MRStep(mapper=self.mapper, reducer=self.reducer)]


if __name__ == "__main__":
    CoOccurrence.run()
