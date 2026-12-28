"""Unit tests for WeRead Gateway client (`weread_client.py`)."""

from __future__ import annotations

from datetime import datetime as dt_cls
import unittest
from unittest.mock import patch

import requests

from tests.helpers import mock_response
from infrastructure.weread import client as weread_client


class TestWeReadClient(unittest.TestCase):
    def test_call_gateway_flat_payload_and_headers(self) -> None:
        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.return_value = mock_response({"errcode": 0, "books": []})
            weread_client.call_gateway("wrk-test-123", "/user/notebooks", {"count": 20, "lastSort": 111})

            mock_post.assert_called_once()
            args, kwargs = mock_post.call_args
            self.assertEqual(args[0], weread_client.GATEWAY_URL)
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer wrk-test-123")
            sent_json = kwargs["json"]
            self.assertEqual(sent_json["api_name"], "/user/notebooks")
            self.assertEqual(sent_json["skill_version"], weread_client.SKILL_VERSION)
            self.assertEqual(sent_json["count"], 20)
            self.assertEqual(sent_json["lastSort"], 111)
            self.assertNotIn("params", sent_json)

    def test_call_gateway_errors_and_upgrade_info(self) -> None:
        self.assertEqual(weread_client.SKILL_VERSION, "1.0.6")
        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.return_value = mock_response({"errcode": -2012, "errmsg": "invalid key"})
            with self.assertRaises(weread_client.WeReadError) as ctx:
                weread_client.call_gateway("wrk-bad", "/user/notebooks")
            self.assertEqual(ctx.exception.errcode, -2012)

        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.return_value = mock_response(
                {"books": [], "upgrade_info": {"latest_version": "1.0.7", "message": "有新版本 1.0.7"}}
            )
            res = weread_client.call_gateway("wrk-ok", "/user/notebooks")
            self.assertIn("upgrade_info", res)
            self.assertEqual(res["upgrade_info"]["latest_version"], "1.0.7")

    def test_fetch_notebooks_pagination_and_note_count(self) -> None:
        page1 = {
            "totalBookCount": 2,
            "totalNoteCount": 14,
            "hasMore": 1,
            "books": [
                {
                    "bookId": "b1",
                    "noteCount": 5,
                    "reviewCount": 2,
                    "bookmarkCount": 1,
                    "sort": 1700000000,
                    "book": {"title": "置身事内", "author": "兰小欢"},
                }
            ],
        }
        page2 = {
            "hasMore": 0,
            "books": [
                {
                    "bookId": "b2",
                    "noteCount": 4,
                    "reviewCount": 1,
                    "bookmarkCount": 1,
                    "sort": 1690000000,
                    "book": {"title": "原则", "author": "瑞·达利欧"},
                }
            ],
        }

        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.side_effect = [mock_response(page1), mock_response(page2)]
            result = weread_client.fetch_notebooks("wrk-test", page_size=1)

            self.assertEqual(mock_post.call_count, 2)
            second_payload = mock_post.call_args_list[1].kwargs["json"]
            self.assertEqual(second_payload["lastSort"], 1700000000)

            self.assertEqual(len(result["books"]), 2)
            self.assertEqual(result["books"][0]["totalNoteCount"], 8)
            self.assertEqual(result["books"][1]["totalNoteCount"], 6)
            self.assertRegex(result["books"][0]["updatedDate"], r"^\d{4}-\d{2}-\d{2}$")

    def test_fetch_book_notes_merges_chapters_and_uses_lowercase_bookid(self) -> None:
        bookmark_resp = {
            "book": {"bookId": "1001", "title": "测试书籍", "author": "作者甲"},
            "chapters": [
                {"chapterUid": 10, "chapterIdx": 1, "title": "第一章 起步"},
                {"chapterUid": 20, "chapterIdx": 2, "title": "第二章 进阶"},
            ],
            "updated": [
                {
                    "bookmarkId": "bm1",
                    "chapterUid": 10,
                    "markText": "第一条核心划线",
                    "range": "10-20",
                    "createTime": 1748563200,
                }
            ],
        }
        reviews_page1 = {
            "hasMore": 1,
            "synckey": 50,
            "reviews": [
                {
                    "review": {
                        "reviewId": "rv1",
                        "chapterUid": 10,
                        "range": "10-20",
                        "abstract": "第一条核心划线",
                        "content": "这是我对第一条划线的想法",
                        "createTime": 1748563300,
                        "star": -1,
                    }
                }
            ],
        }
        reviews_page2 = {
            "hasMore": 0,
            "synckey": 50,
            "reviews": [
                {
                    "review": {
                        "reviewId": "rv2",
                        "content": "这是一条整本书的总结评价",
                        "createTime": 1748563400,
                        "star": 5,
                    }
                }
            ],
        }

        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.side_effect = [
                mock_response(bookmark_resp),
                mock_response(reviews_page1),
                mock_response(reviews_page2),
            ]
            data = weread_client.fetch_book_notes("wrk-test", "1001")

            rv_call_payload = mock_post.call_args_list[1].kwargs["json"]
            self.assertEqual(rv_call_payload["api_name"], "/review/list/mine")
            self.assertEqual(rv_call_payload["bookid"], "1001")
            self.assertNotIn("bookId", rv_call_payload)

            self.assertEqual(data["stats"]["highlightCount"], 1)
            self.assertEqual(data["stats"]["thoughtCount"], 2)
            self.assertEqual(len(data["chapters"]), 2)
            self.assertEqual(data["chapters"][0]["title"], "第一章 起步")
            self.assertEqual(data["chapters"][0]["notes"][0]["thought"], "这是我对第一条划线的想法")
            self.assertEqual(data["chapters"][1]["title"], "整书评 / 未归类")

    def test_fetch_notes_by_date_filters_groups_and_skips_old_books(self) -> None:
        fake_notebooks = {
            "totalBookCount": 2,
            "totalNoteCount": 3,
            "books": [
                {
                    "bookId": "b_new",
                    "title": "新近阅读",
                    "author": "作者A",
                    "deepLink": "",
                    "sort": 1765728000,
                    "updatedDate": "2025-12-15",
                    "totalNoteCount": 2,
                },
                {
                    "bookId": "b_old",
                    "title": "很久以前",
                    "author": "作者B",
                    "deepLink": "",
                    "sort": 1704067200,
                    "updatedDate": "2024-01-01",
                    "totalNoteCount": 1,
                },
            ],
        }
        fake_book_notes = {
            "book": {"bookId": "b_new", "title": "新近阅读", "author": "作者A", "deepLink": ""},
            "chapters": [
                {
                    "chapterKey": "uid:1",
                    "title": "第一章",
                    "notes": [
                        {
                            "id": "n1",
                            "kind": "highlight",
                            "chapterUid": 1,
                            "chapterTitle": "第一章",
                            "text": "近期划线内容",
                            "thought": "",
                            "thoughts": [],
                            "createTime": 1765728000,
                            "date": "2025-12-15",
                        },
                        {
                            "id": "n2",
                            "kind": "highlight",
                            "chapterUid": 1,
                            "chapterTitle": "第一章",
                            "text": "早先划线但近期有新想法",
                            "thought": "新的反思",
                            "thoughts": [
                                {"reviewId": "r1", "content": "新的反思", "date": "2025-12-14"}
                            ],
                            "createTime": 1700000000,
                            "date": "2023-11-15",
                        },
                        {
                            "id": "n3",
                            "kind": "highlight",
                            "chapterUid": 1,
                            "chapterTitle": "第一章",
                            "text": "范围外的旧划线",
                            "thought": "",
                            "thoughts": [],
                            "createTime": 1700000000,
                            "date": "2023-11-15",
                        },
                    ],
                }
            ],
            "stats": {"highlightCount": 3, "thoughtCount": 1, "totalExportedCount": 3},
        }

        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=fake_notebooks),
            patch("infrastructure.weread.client.fetch_book_notes", return_value=fake_book_notes) as mock_fetch_book,
            patch(
                "infrastructure.weread.client.call_gateway",
                return_value={"readLongest": [{"book": {"bookId": "b_new"}, "readTime": 2400}], "books": []},
            ),
        ):
            res = weread_client.fetch_notes_by_date("wrk-test", "2025-12-10", "2025-12-15")
            mock_fetch_book.assert_called_once_with("wrk-test", "b_new")
            self.assertEqual(res["scannedBooks"], 1)
            self.assertEqual(res["totalNoteCount"], 2)
            self.assertEqual(res["recentActiveDates"], ["2025-12-15", "2024-01-01"])
            self.assertEqual([d["date"] for d in res["days"]], ["2025-12-15", "2025-12-14"])
            self.assertEqual(res["days"][0]["notes"][0]["id"], "b_new:n1")
            self.assertEqual(res["days"][0]["notes"][0]["bookTitle"], "新近阅读")
            self.assertEqual(res["days"][1]["notes"][0]["id"], "b_new:n2")
            self.assertEqual(len(res["books"]), 1)
            self.assertEqual(res["books"][0]["readTimeSeconds"], 2400)
            self.assertEqual(res["books"][0]["noteCountInRange"], 2)

    def test_fetch_reading_calendar_and_all_notes(self) -> None:
        ts_day1 = str(int(dt_cls(2026, 12, 1, 0, 0, 0).timestamp()))
        ts_day2 = str(int(dt_cls(2026, 12, 2, 0, 0, 0).timestamp()))
        ts_day3 = str(int(dt_cls(2026, 12, 3, 0, 0, 0).timestamp()))
        with patch("infrastructure.weread.client.call_gateway") as mock_gw:
            mock_gw.return_value = {
                "totalReadTime": 4500,
                "readDays": 3,
                "dayAverageReadTime": 300,
                "readTimes": {ts_day1: 300, ts_day2: 1200, ts_day3: 3900},
            }
            cal = weread_client.fetch_reading_calendar("wrk-test", 2026, 12)
            self.assertEqual(cal["readDays"], 3)
            self.assertEqual(cal["totalReadFormatted"], "1小时15分钟")
            self.assertEqual(cal["days"]["2026-12-01"]["level"], 1)
            self.assertEqual(cal["days"]["2026-12-02"]["level"], 2)
            self.assertEqual(cal["days"]["2026-12-03"]["level"], 4)

        with (
            patch(
                "infrastructure.weread.client.fetch_notebooks",
                return_value={"books": [{"bookId": "b_old", "title": "旧书", "sort": 1000, "updatedDate": "2020-01-01"}]},
            ),
            patch(
                "infrastructure.weread.client.fetch_book_notes",
                return_value={
                    "book": {"bookId": "b_old", "title": "旧书", "author": "甲"},
                    "chapters": [{"notes": [{"id": "old1", "text": "旧笔记", "date": "2020-01-01", "createTime": 1000}]}],
                },
            ),
            patch("infrastructure.weread.client.call_gateway", return_value={}),
        ):
            all_res = weread_client.fetch_notes_by_date("wrk-test", "2026-12-01", "2026-12-15", all_notes=True)
            self.assertTrue(all_res["allNotes"])
            self.assertEqual(all_res["totalNoteCount"], 1)
            self.assertEqual(all_res["books"][0]["bookId"], "b_old")

    def test_weread_test_connection(self) -> None:
        with patch("infrastructure.weread.client.requests.post") as mock_post:
            mock_post.return_value = mock_response(
                {"totalBookCount": 12, "totalNoteCount": 88, "books": []}
            )
            res = weread_client.test_connection("wrk-test")
            self.assertTrue(res["connected"])
            self.assertEqual(res["totalBookCount"], 12)
            self.assertEqual(res["totalNoteCount"], 88)
            self.assertIn("latencyMs", res)

    def test_fetch_reading_stats_overview(self) -> None:
        now = dt_cls.now()
        ts_day1 = str(int(dt_cls(now.year, now.month, 1, 0, 0, 0).timestamp()))
        readdata_payload = {
            "totalReadTime": 5400,
            "readDays": 4,
            "dayAverageReadTime": 1350,
            "compare": 0.25,
            "readTimes": {ts_day1: 3600},
            "readLongest": [
                {"book": {"bookId": "b1", "title": "置身事内", "author": "兰小欢"}, "readTime": 3600, "tags": ["笔记最多"]},
                {"albumInfo": {"albumId": "a1", "name": "经济史专辑", "authorName": "主讲人"}, "readTime": 1800, "tags": []},
            ],
            "preferCategory": [{"categoryId": 1, "categoryTitle": "经济理财", "readingTime": 3600, "readingCount": 2, "val": 100}],
            "preferCategoryWord": "偏好阅读经济理财",
            "preferTime": [600 if i == 16 else 0 for i in range(24)],
            "preferTimeWord": "偏好夜间阅读",
            "preferAuthor": [{"name": "兰小欢", "count": 1, "readTime": "1小时0分钟"}],
            "readRate": 85,
            "wrReadTime": 3600,
            "wrListenTime": 1800,
        }
        shelf_payload = {
            "books": [{"bookId": "b1", "finishReading": 1, "secret": 0}, {"bookId": "b2", "finishReading": 0, "secret": 1}],
            "albums": [{"albumInfo": {"albumId": "a1"}, "albumInfoExtra": {"secret": 0}}],
            "mp": {"name": "文章收藏"},
        }
        notebooks_payload = {"totalBookCount": 2, "totalNoteCount": 19, "books": []}

        def _fake_gw(api_key: str, api_name: str, payload=None, timeout=20):
            if api_name == "/readdata/detail":
                return readdata_payload
            if api_name == "/shelf/sync":
                return shelf_payload
            return {}

        with (
            patch("infrastructure.weread.client.call_gateway", side_effect=_fake_gw),
            patch("infrastructure.weread.client.fetch_notebooks", return_value=notebooks_payload),
        ):
            res = weread_client.fetch_reading_stats_overview("wrk-test", mode="monthly", year=now.year, month=now.month)
            self.assertEqual(res["summary"]["totalReadSeconds"], 5400)
            self.assertEqual(res["summary"]["totalReadFormatted"], "1小时30分钟")
            self.assertEqual(res["summary"]["compare"], 0.25)
            self.assertEqual(res["shelf"]["totalItems"], 4)
            self.assertEqual(res["shelf"]["ebookCount"], 2)
            self.assertEqual(res["shelf"]["albumCount"], 1)
            self.assertTrue(res["shelf"]["hasMp"])
            self.assertEqual(res["shelf"]["finishedCount"], 1)
            self.assertEqual(res["shelf"]["privateCount"], 2)
            self.assertEqual(len(res["readLongest"]), 2)
            self.assertFalse(res["readLongest"][0]["isAlbum"])
            self.assertTrue(res["readLongest"][1]["isAlbum"])
            self.assertEqual(res["preferences"]["preferTimeSlots"][0]["hour"], 6)
            self.assertEqual(res["preferences"]["preferTimeSlots"][16]["hour"], 22)
            self.assertEqual(res["preferences"]["preferTimeSlots"][16]["seconds"], 600)

    def test_fetch_notes_by_topic(self) -> None:
        nb_payload = {
            "books": [
                {"bookId": "b1", "title": "置身事内", "author": "兰小欢", "totalNoteCount": 3},
                {"bookId": "b2", "title": "全球通史", "author": "斯塔夫里阿诺斯", "totalNoteCount": 4},
                {"bookId": "b3", "title": "明朝那些事儿", "author": "当年明月", "totalNoteCount": 2},
            ]
        }
        shelf_payload = {
            "books": [
                {"bookId": "b1", "category": "经济理财-商业"},
                {"bookId": "b2", "category": "历史-世界史"},
                {"bookId": "b3", "category": "历史-中国古代"},
            ]
        }
        notes_by_id = {
            "b1": {
                "book": {"bookId": "b1", "title": "置身事内", "author": "兰小欢"},
                "chapters": [{"title": "第一章", "notes": [{"id": "n1", "kind": "highlight", "chapterTitle": "第一章", "text": "激励机制决定行为。", "thought": "关键在于激励相容", "createTime": 1700000100}]}],
            },
            "b2": {
                "book": {"bookId": "b2", "title": "全球通史", "author": "斯塔夫里阿诺斯"},
                "chapters": [{"title": "第一章", "notes": [{"id": "h1", "kind": "highlight", "chapterTitle": "第一章", "text": "文明交流推动历史演进。", "thought": "", "createTime": 1700000200}]}],
            },
            "b3": {
                "book": {"bookId": "b3", "title": "明朝那些事儿", "author": "当年明月"},
                "chapters": [{"title": "第二章", "notes": [{"id": "h2", "kind": "highlight", "chapterTitle": "第二章", "text": "制度变迁的历史周期律。", "thought": "", "createTime": 1700000300}]}],
            },
        }
        with (
            patch("infrastructure.weread.client.fetch_notebooks", return_value=nb_payload),
            patch("infrastructure.weread.client.call_gateway", return_value=shelf_payload),
            patch("infrastructure.weread.client.fetch_book_notes", side_effect=lambda _k, bid: notes_by_id[bid]) as mock_bn,
        ):
            init_res = weread_client.fetch_notes_by_topic("wrk-test", "", "")
            self.assertTrue(init_res["requiresQuery"])
            self.assertEqual([c["name"] for c in init_res["categories"]], ["历史", "经济理财"])
            self.assertEqual(init_res["categories"][0]["bookCount"], 2)
            self.assertEqual(init_res["categories"][0]["totalNoteCount"], 6)
            mock_bn.assert_not_called()

            res_hist = weread_client.fetch_notes_by_topic("wrk-test", keyword="", category="历史")
            self.assertEqual(res_hist["totalNoteCount"], 2)
            self.assertTrue(all(n["category"] == "历史" for n in res_hist["notes"]))
            self.assertEqual({n["bookId"] for n in res_hist["notes"]}, {"b2", "b3"})

            res_econ = weread_client.fetch_notes_by_topic("wrk-test", keyword="激励", category="经济理财")
            self.assertEqual(res_econ["totalNoteCount"], 1)
            self.assertEqual(res_econ["notes"][0]["id"], "b1:n1")
            self.assertEqual(res_econ["notes"][0]["category"], "经济理财")

    def test_call_gateway_transient_retry_and_no_auth_retry(self) -> None:
        with (
            patch("infrastructure.weread.client.time.sleep", return_value=None),
            patch(
                "infrastructure.weread.client.requests.post",
                side_effect=[
                    requests.ConnectionError("temporary reset"),
                    mock_response({"errcode": 0, "ok": True}, status_code=200),
                ],
            ) as mock_post,
        ):
            data = weread_client.call_gateway("wrk-retry", "/user/notebooks")
            self.assertTrue(data["ok"])
            self.assertEqual(mock_post.call_count, 2)

        with (
            patch("infrastructure.weread.client.time.sleep", return_value=None),
            patch(
                "infrastructure.weread.client.requests.post",
                return_value=mock_response({"errcode": -2012, "errmsg": "invalid token"}, status_code=200),
            ) as mock_auth_fail,
        ):
            with self.assertRaises(weread_client.WeReadError):
                weread_client.call_gateway("wrk-bad", "/user/notebooks")
            self.assertEqual(mock_auth_fail.call_count, 1)

    def test_fetch_book_recommendations_and_similar_books(self) -> None:
        rec_payload = {
            "books": [
                {
                    "bookId": "r1",
                    "title": "社会性动物",
                    "author": "阿伦森",
                    "cover": "https://example.com/c.jpg",
                    "intro": "经典教材",
                    "category": "心理",
                    "reason": "与你最近阅读相关",
                    "readingCount": 3456,
                    "searchIdx": 12,
                    "newRating": 91.5,
                    "newRatingCount": 800,
                    "newRatingDetail": {"title": "神作"},
                    "readerLink": "weread://reader?bookId=r1",
                    "deepLink": "weread://book?bookId=r1",
                },
                {
                    "bookId": "r2",
                    "title": "影响力",
                    "author": "西奥迪尼",
                },
            ]
        }
        with patch("infrastructure.weread.client.call_gateway", return_value=rec_payload) as mock_gw:
            res = weread_client.fetch_book_recommendations("wrk-test", context="推荐心理学", count=12, max_idx=0)
            self.assertEqual(res["mode"], "recommend")
            self.assertEqual(len(res["books"]), 2)
            self.assertEqual(res["books"][0]["ratingTitle"], "神作")
            self.assertEqual(res["books"][0]["readerLink"], "weread://reader?bookId=r1")
            self.assertEqual(res["books"][1]["readerLink"], "")
            self.assertEqual(res["books"][1]["deepLink"], "")
            self.assertEqual(res["nextMaxIdx"], 12)
            self.assertTrue(res["hasMore"])
            mock_gw.assert_called_once_with(
                "wrk-test",
                "/book/recommend",
                {"context": "推荐心理学", "count": 12, "maxIdx": 0},
            )

        sim_payload = {
            "booksimilar": {
                "sessionId": "sess-9",
                "books": [
                    {
                        "idx": 5,
                        "book": {
                            "bookInfo": {
                                "bookId": "s1",
                                "title": "乌合之众",
                                "author": "勒庞",
                                "deepLink": "weread://book?bookId=s1",
                            }
                        },
                    }
                ],
            }
        }
        with patch("infrastructure.weread.client.call_gateway", return_value=sim_payload) as mock_gw:
            res_sim = weread_client.fetch_similar_books(
                "wrk-test",
                "r1",
                context="找类似《社会性动物》的书",
                count=12,
                max_idx=0,
                session_id="",
            )
            self.assertEqual(res_sim["mode"], "similar")
            self.assertEqual(res_sim["sessionId"], "sess-9")
            self.assertEqual(res_sim["nextMaxIdx"], 5)
            self.assertEqual(res_sim["books"][0]["title"], "乌合之众")
            self.assertEqual(res_sim["books"][0]["deepLink"], "weread://book?bookId=s1")
            mock_gw.assert_called_once_with(
                "wrk-test",
                "/book/similar",
                {"bookId": "r1", "context": "找类似《社会性动物》的书", "count": 12, "maxIdx": 0},
            )

        with self.assertRaises(weread_client.WeReadError):
            weread_client.fetch_similar_books("wrk-test", "")

    def test_search_store_and_book_info(self) -> None:
        # scope=10 request often receives results[].scope=17; must NOT filter it out.
        search_payload = {
            "sid": "sid-search-1",
            "hasMore": 1,
            "results": [
                {
                    "title": "电子书",
                    "scope": 17,
                    "scopeCount": 120,
                    "books": [
                        {
                            "searchIdx": 3,
                            "readingCount": 5400,
                            "newRating": 93.0,
                            "newRatingCount": 2100,
                            "newRatingDetail": {"title": "神作"},
                            "bookInfo": {
                                "bookId": "b-3body",
                                "title": "三体",
                                "author": "刘慈欣",
                                "publisher": "重庆出版社",
                                "category": "科幻",
                                "soldout": 1,
                                "readerLink": "weread://reader?bookId=b-3body",
                            },
                        }
                    ],
                }
            ],
        }
        with patch("infrastructure.weread.client.call_gateway", return_value=search_payload) as mock_gw:
            res = weread_client.search_store("wrk-test", "三体", scope=10, context="帮我搜一下三体", max_idx=0)
            self.assertEqual(res["scope"], 10)
            self.assertEqual(len(res["groups"]), 1)
            self.assertEqual(res["groups"][0]["scope"], 17)
            item = res["groups"][0]["items"][0]
            self.assertEqual(item["title"], "三体")
            self.assertTrue(item["soldout"])
            self.assertEqual(item["ratingTitle"], "神作")
            self.assertEqual(res["nextMaxIdx"], 3)
            self.assertTrue(res["hasMore"])
            # count omitted when None
            mock_gw.assert_called_once_with(
                "wrk-test",
                "/store/search",
                {"keyword": "三体", "scope": 10, "context": "帮我搜一下三体", "maxIdx": 0},
            )

        multi_payload = {
            "sid": "sid-multi",
            "hasMore": 0,
            "results": [
                {"title": "电子书", "scope": 17, "books": [{"searchIdx": 1, "bookInfo": {"bookId": "b1", "title": "书A"}}]},
                {"title": "作者", "scope": 6, "books": [{"searchIdx": 2, "title": "刘慈欣"}]},
            ],
        }
        with patch("infrastructure.weread.client.call_gateway", return_value=multi_payload):
            res_multi = weread_client.search_store("wrk-test", "刘慈欣", scope=0)
            self.assertEqual(len(res_multi["groups"]), 2)
            self.assertEqual(res_multi["groups"][1]["items"][0]["itemType"], "generic")
            self.assertFalse(res_multi["hasMore"])

        info_payload = {
            "bookId": "b-3body",
            "title": "三体",
            "author": "刘慈欣",
            "translator": "",
            "cover": "https://example.com/3body.jpg",
            "intro": "地球往事三部曲",
            "category": "科幻",
            "publisher": "重庆出版社",
            "publishTime": 1704067200,
            "isbn": "9787536692930",
            "wordCount": 200000,
            "newRating": 93.0,
            "newRatingCount": 2100,
            "newRatingDetail": {"title": "神作"},
            "readerLink": "weread://reader?bookId=b-3body",
        }
        with patch("infrastructure.weread.client.call_gateway", return_value=info_payload) as mock_gw:
            info = weread_client.fetch_book_info("wrk-test", "b-3body")
            self.assertEqual(info["title"], "三体")
            self.assertEqual(info["publishTime"], "2024-01-01")
            self.assertEqual(info["wordCount"], 200000)
            self.assertEqual(info["ratingTitle"], "神作")
            mock_gw.assert_called_once_with("wrk-test", "/book/info", {"bookId": "b-3body"})

        with self.assertRaises(weread_client.WeReadError):
            weread_client.search_store("wrk-test", "   ")
        with self.assertRaises(weread_client.WeReadError):
            weread_client.fetch_book_info("wrk-test", "")
