from jobfeed.feed import load, search

def test_search():
    jobs = load()
    r = search(jobs, city="pune", role_contains="ANALYST")
    assert r and all(j["city"] == "Pune" and "analyst" in j["title"].lower() for j in r)
    assert [j["posted_on"] for j in r] == sorted((j["posted_on"] for j in r), reverse=True)
    assert len(search(jobs, fresher_only=False)) > len(search(jobs))
    assert search(jobs, city="Bangalore") == search(jobs, city="Bengaluru") != []
