#!/usr/bin/env python3
import os
import sys
import json
import re
import googleapiclient.discovery
from google.oauth2.credentials import Credentials

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TOKEN_FILES = [
    os.path.join(BASE_DIR, "token_secondary.json"),
    os.path.join(BASE_DIR, "token.json")
]
OFFICIAL_CHANNEL_ID = "UCGZKYQYDbCg-xtUVYyShO-A"
REPORT_FILE = os.path.join(BASE_DIR, "analytics_performance_report.json")
GROWTH_SIGNALS_FILE = os.path.join(BASE_DIR, "channel_growth_signals.json")
WEEKLY_BRIEF_FILE = os.path.join(BASE_DIR, "weekly_channel_brief.md")

def get_services():
    services = []
    for tf in TOKEN_FILES:
        if os.path.exists(tf):
            try:
                creds = Credentials.from_authorized_user_file(tf)
                s = googleapiclient.discovery.build("youtube", "v3", credentials=creds)
                services.append((os.path.basename(tf), s))
            except Exception:
                pass
    return services


def get_retention_autopsy_curves(yt_a, video_ids: list, start_date: str, end_date: str, max_videos: int = 6) -> dict:
    """
    Pulls elapsedVideoTimeRatio audience retention curves from YouTube Analytics API v2
    for top/recent long-form episodes to measure ~30s opening hold and mid-episode retention.
    """
    curves = {}
    if yt_a is None or not video_ids:
        return curves
    for vid in list(dict.fromkeys(video_ids))[:max(1, int(max_videos))]:
        try:
            q = yt_a.reports().query(
                ids=f"channel=={OFFICIAL_CHANNEL_ID}",
                startDate=start_date,
                endDate=end_date,
                filters=f"video=={vid}",
                dimensions="elapsedVideoTimeRatio",
                metrics="audienceWatchRatio,relativeRetentionPerformance",
            ).execute()
            rows = q.get("rows") or []
            if not rows:
                continue
            pts = []
            for r in rows:
                try:
                    pts.append((float(r[0]), float(r[1]), float(r[2]) if len(r) > 2 else 1.0))
                except Exception:
                    continue
            if not pts:
                continue
            # ~30s hold proxy (2% to 6% elapsed point) & midpoint hold (45% to 55%)
            early_pts = [p for p in pts if 0.02 <= p[0] <= 0.06]
            mid_pts = [p for p in pts if 0.45 <= p[0] <= 0.55]
            ret_30s = round((early_pts[0][1] if early_pts else pts[min(2, len(pts) - 1)][1]) * 100.0, 1)
            ret_mid = round((mid_pts[0][1] if mid_pts else pts[len(pts) // 2][1]) * 100.0, 1)
            avg_rel = round(sum(p[2] for p in pts) / len(pts), 2)
            curves[vid] = {
                "ret_30s_proxy_pct": ret_30s,
                "ret_mid_pct": ret_mid,
                "avg_relative_retention": avg_rel,
            }
        except Exception:
            continue
    return curves


def get_analytics_v2_telemetry(retention_sample_ids: list = None):
    """
    Queries YouTube Analytics API v2 for channel-wide and per-video Watch Time,
    Average View Duration (AVD), Retention (Average View Percentage), and Traffic Sources.
    """
    for tf in TOKEN_FILES:
        if not os.path.exists(tf):
            continue
        try:
            creds = Credentials.from_authorized_user_file(tf)
            yt_a = googleapiclient.discovery.build("youtubeAnalytics", "v2", credentials=creds)
            from datetime import datetime, timezone
            end_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            start_date = "2026-09-01"

            ch_res = yt_a.reports().query(
                ids=f"channel=={OFFICIAL_CHANNEL_ID}",
                startDate=start_date,
                endDate=end_date,
                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,subscribersLost,likes,comments,shares",
            ).execute()
            ch_row = (ch_res.get("rows") or [[0, 0, 0, 0, 0, 0, 0, 0, 0]])[0]
            channel_totals = {
                "views": ch_row[0],
                "estimated_minutes_watched": ch_row[1],
                "estimated_hours_watched": round(ch_row[1] / 60.0, 1),
                "average_view_duration_sec": ch_row[2],
                "average_view_percentage": round(ch_row[3], 2),
                "subscribers_gained": ch_row[4],
                "subscribers_lost": ch_row[5],
                "likes": ch_row[6],
                "comments": ch_row[7],
                "shares": ch_row[8],
            }

            vid_res = yt_a.reports().query(
                ids=f"channel=={OFFICIAL_CHANNEL_ID}",
                startDate=start_date,
                endDate=end_date,
                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained,likes",
                dimensions="video",
                sort="-estimatedMinutesWatched",
                maxResults=200,
            ).execute()
            per_video = {}
            for r in vid_res.get("rows", []):
                per_video[r[0]] = {
                    "watch_minutes": r[2],
                    "avd_sec": r[3],
                    "avd_min": round(r[3] / 60.0, 2),
                    "retention_pct": round(r[4], 2),
                    "subs_gained": r[5],
                }

            ts_res = yt_a.reports().query(
                ids=f"channel=={OFFICIAL_CHANNEL_ID}",
                startDate=start_date,
                endDate=end_date,
                metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage",
                dimensions="insightTrafficSourceType",
                sort="-estimatedMinutesWatched",
            ).execute()
            traffic_sources = []
            for r in ts_res.get("rows", []):
                traffic_sources.append({
                    "source": r[0],
                    "views": r[1],
                    "watch_minutes": r[2],
                    "avd_sec": r[3],
                    "retention_pct": round(r[4], 2),
                })

            ret_curves = get_retention_autopsy_curves(yt_a, retention_sample_ids or [], start_date, end_date, max_videos=6)
            return {
                "channel_totals": channel_totals,
                "per_video": per_video,
                "traffic_sources": traffic_sources,
                "retention_curves": ret_curves,
                "yt_a": yt_a,
                "start_date": start_date,
                "end_date": end_date,
            }
        except Exception as e:
            print(f"[ANALYTICS v2] Notice ({os.path.basename(tf)}): {e}")
    return {"channel_totals": {}, "per_video": {}, "traffic_sources": [], "retention_curves": {}}

def extract_canonical_series_name(title: str) -> str:
    """
    Normalizes both long-form titles and '#Shorts' titles (including ' | CoD: MW4 DMZ #Shorts',
    '— Grand Theft Auto VI #Shorts', etc.) into a single canonical series key so Analytics v2
    attribution aligns Shorts and long-form performance cleanly.
    """
    clean_t = re.sub(r"(?i)\bwalk[- ]?throughs?\b|\bwalkthrus?\b", "Playthrough", str(title or "")).strip()
    is_short = "#shorts" in clean_t.lower()
    cand = clean_t
    if is_short:
        if " | " in clean_t:
            cand = clean_t.rsplit(" | ", 1)[-1]
        elif " — " in clean_t:
            cand = clean_t.rsplit(" — ", 1)[-1]
        cand = re.sub(r"(?i)#shorts?\b|\bpush\b|\bhighlight\b", "", cand).strip(" -|—:")
    low = f"{cand} {clean_t}".lower()

    if ("cod" in low or "call of duty" in low or "mw4" in low or "modern warfare 4" in low):
        if "dmz" in low:
            return "Call of Duty: Modern Warfare 4 DMZ"
        if "multiplayer" in low or "shipment" in low or "gunfight" in low or "kill confirmed" in low:
            return "Call of Duty: Modern Warfare 4 Multiplayer"
        return "Call of Duty: Modern Warfare 4"
    if "grand theft auto vi" in low or "grand theft auto 6" in low or "gta vi" in low or "gta 6" in low:
        return "Grand Theft Auto VI"
    if "witcher 3" in low or "wild hunt" in low:
        return "The Witcher 3: Wild Hunt"
    if "poppy playtime" in low:
        m_ch = re.search(r"chapter\s*(\d+)", low)
        return f"Poppy Playtime: Chapter {m_ch.group(1)}" if m_ch else "Poppy Playtime: Chapter 1"
    if "afk journey" in low or "afk stage" in low:
        return "AFK Journey"
    if "plinkidle" in low:
        return "PlinkIdle"
    if "shred dead" in low:
        return "Shred Dead"
    if "clicky islands" in low:
        return "Clicky Islands"
    if "crimson desert" in low:
        return "Crimson Desert"
    if "cyberpunk 2077" in low:
        return "Cyberpunk 2077"
    if "marvel rivals" in low:
        return "Marvel Rivals"
    if "little nightmares" in low:
        return "Little Nightmares II" if ("ii" in low or "2" in low) else "Little Nightmares"
    if "hell is us" in low:
        return "Hell Is Us"
    if "it takes two" in low:
        return "It Takes Two"
    if "ball x pit" in low:
        return "Ball X Pit"
    if "click the button" in low:
        return "Click The Button"

    return clean_t.split(" - ")[0].split(" (Vol")[0].strip() or "Gaming"


def analyze_channel_performance():
    print("[ANALYTICS OPTIMIZER] Auditing video performance metrics & CTR signals...")
    services = get_services()
    if not services:
        print("No valid authentication tokens found.")
        return

    service = None
    items = []
    for t_name, s in services:
        try:
            # First try official channel ID
            resp = s.channels().list(id=OFFICIAL_CHANNEL_ID, part="contentDetails,statistics").execute()
            items = resp.get("items", [])
            if not items:
                resp = s.channels().list(mine=True, part="contentDetails,statistics").execute()
                items = resp.get("items", [])
            if items:
                service = s
                print(f"Connected successfully via {t_name}")
                break
        except Exception as e:
            print(f"Token {t_name} failed: {e}")
            continue
    if not items:
        print("No channel stats found.")
        return
        
    stats = items[0]["statistics"]
    print(f"Total Channel Views: {stats.get('viewCount')}")
    print(f"Total Subscribers: {stats.get('subscriberCount')}")
    print(f"Total Uploaded Videos: {stats.get('videoCount')}")
    
    uploads_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    vids = []
    pt = None
    while True:
        playlist_resp = service.playlistItems().list(
            playlistId=uploads_id,
            part="snippet,contentDetails",
            maxResults=50,
            pageToken=pt
        ).execute()
        vids.extend([item["contentDetails"]["videoId"] for item in playlist_resp.get("items", [])])
        pt = playlist_resp.get("nextPageToken")
        if not pt or len(vids) >= 250:
            break
    vids = list(dict.fromkeys(vids))

    from datetime import datetime, timezone
    from collections import defaultdict
    now_utc = datetime.now(timezone.utc)

    v2_telemetry = get_analytics_v2_telemetry()
    v2_per_video = v2_telemetry.get("per_video", {})
    v2_totals = v2_telemetry.get("channel_totals", {})
    if v2_totals:
        print(
            f"YouTube Analytics v2 Telemetry -> Watch Time: {v2_totals.get('estimated_minutes_watched')} mins "
            f"({v2_totals.get('estimated_hours_watched')} hrs) | Overall AVD: {v2_totals.get('average_view_duration_sec')}s | "
            f"Retention: {v2_totals.get('average_view_percentage')}%"
        )

    video_stats = []
    series_breakdown = defaultdict(lambda: {"lf_views": 0, "lf_count": 0, "shorts_views": 0, "shorts_count": 0, "likes": 0, "watch_minutes": 0.0})

    for i in range(0, len(vids), 50):
        chunk = vids[i:i + 50]
        v_resp = service.videos().list(
            part="snippet,statistics,status",
            id=",".join(chunk)
        ).execute()

        for item in v_resp.get("items", []):
            if item.get("status", {}).get("privacyStatus") != "public":
                continue
            vid_id = item["id"]
            snip = item["snippet"]
            st = item.get("statistics", {})
            title = snip.get("title", "")
            clean_t = re.sub(r"(?i)\bwalk-?through\b", "Playthrough", title)
            views = int(st.get("viewCount", 0))
            likes = int(st.get("likeCount", 0))
            comments = int(st.get("commentCount", 0))
            pub_str = snip.get("publishedAt")
            days_live = 1.0
            if pub_str:
                try:
                    pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                    days_live = max(0.5, (now_utc - pub_dt).total_seconds() / 86400.0)
                except Exception:
                    pass
            velocity = round(views / days_live, 2)
            is_short = "#shorts" in clean_t.lower()
            game_key = extract_canonical_series_name(clean_t)

            v2_vid = v2_per_video.get(vid_id, {})
            watch_mins = float(v2_vid.get("watch_minutes", 0.0))
            avd_sec = float(v2_vid.get("avd_sec", 0.0))
            retention_pct = float(v2_vid.get("retention_pct", 0.0))

            sb = series_breakdown[game_key]
            sb["likes"] += likes
            sb["watch_minutes"] += watch_mins
            if is_short:
                sb["shorts_count"] += 1
                sb["shorts_views"] += views
            else:
                sb["lf_count"] += 1
                sb["lf_views"] += views

            video_stats.append({
                "video_id": vid_id,
                "title": clean_t,
                "is_short": is_short,
                "published_at": pub_str,
                "views": views,
                "watch_minutes": watch_mins,
                "avd_sec": avd_sec,
                "avd_min": round(avd_sec / 60.0, 2) if avd_sec else 0.0,
                "retention_pct": retention_pct,
                "likes": likes,
                "comments": comments,
                "days_live": round(days_live, 1),
                "views_per_day": velocity,
                "engagement_rate": round((likes + comments) / max(1, views), 4)
            })

    sorted_by_views = sorted(video_stats, key=lambda x: x["views"], reverse=True)
    sorted_by_watch_time = sorted(video_stats, key=lambda x: x.get("watch_minutes", 0.0), reverse=True)
    sorted_by_velocity = sorted(video_stats, key=lambda x: x["views_per_day"], reverse=True)

    # Pull retention autopsy curves for top 4 long-form + 2 newest long-form videos if yt_a is live
    retention_curves = v2_telemetry.get("retention_curves", {})
    lf_watch = [v["video_id"] for v in sorted_by_watch_time if not v.get("is_short")][:4]
    lf_recent = [
        v["video_id"] for v in sorted(
            [x for x in video_stats if not x.get("is_short")],
            key=lambda x: x.get("published_at") or "",
            reverse=True,
        )[:2]
    ]
    sample_ret_ids = list(dict.fromkeys(lf_watch + lf_recent))
    if not retention_curves and v2_telemetry.get("yt_a") and sample_ret_ids:
        retention_curves = get_retention_autopsy_curves(
            v2_telemetry["yt_a"],
            sample_ret_ids,
            v2_telemetry.get("start_date", "2026-09-01"),
            v2_telemetry.get("end_date", now_utc.strftime("%Y-%m-%d")),
            max_videos=6,
        )

    print("\n=== TOP PERFORMING ARCHIVE VIDEOS (TOTAL VIEWS) ===")
    for idx, v in enumerate(sorted_by_views[:8], 1):
        print(f"{idx}. {v['title']} -> {v['views']} views ({v['views_per_day']}/day) | {v['watch_minutes']} watch mins | AVD {v['avd_sec']}s")

    print("\n=== TOP WATCH TIME LEADERS (ESTIMATED MINUTES WATCHED) ===")
    for idx, v in enumerate(sorted_by_watch_time[:8], 1):
        print(f"{idx}. {v['title']} -> {v['watch_minutes']} watch mins | AVD {v['avd_min']}m ({v['retention_pct']}% retention) | {v['views']} views")

    print("\n=== HIGHEST VELOCITY RELEASES (VIEWS / DAY) ===")
    for idx, v in enumerate(sorted_by_velocity[:6], 1):
        print(f"{idx}. {v['title']} -> {v['views_per_day']} views/day ({v['views']} total in {v['days_live']}d)")

    series_summary = {}
    missing_shorts_series = []
    for g, sb in sorted(series_breakdown.items(), key=lambda x: (x[1]["lf_views"] + x[1]["shorts_views"]), reverse=True):
        lf_avg = round(sb["lf_views"] / max(1, sb["lf_count"]), 1) if sb["lf_count"] else 0.0
        sh_avg = round(sb["shorts_views"] / max(1, sb["shorts_count"]), 1) if sb["shorts_count"] else 0.0
        mult = round(sh_avg / max(1.0, lf_avg), 1) if (sh_avg and lf_avg) else None
        series_summary[g] = {
            "total_views": sb["lf_views"] + sb["shorts_views"],
            "watch_minutes": round(sb["watch_minutes"], 1),
            "long_form_videos": sb["lf_count"],
            "long_form_avg_views": lf_avg,
            "shorts_videos": sb["shorts_count"],
            "shorts_avg_views": sh_avg,
            "shorts_multiplier": f"{mult}x" if mult else "N/A"
        }
        if sb["lf_count"] >= 3 and sb["shorts_count"] == 0:
            missing_shorts_series.append(f"{g} ({sb['lf_count']} long-form episodes, 0 Shorts)")

    refresh_candidates = [
        v for v in video_stats
        if not v["is_short"] and v["days_live"] >= 7 and v["views"] < 5
    ][:10]

    report_payload = {
        "generated_at": now_utc.isoformat(),
        "channel_stats": stats,
        "analytics_v2_channel_totals": v2_totals,
        "analytics_v2_traffic_sources": v2_telemetry.get("traffic_sources", []),
        "retention_autopsy_curves": retention_curves,
        "top_videos_by_views": sorted_by_views[:12],
        "top_videos_by_watch_time": sorted_by_watch_time[:12],
        "top_videos_by_velocity": sorted_by_velocity[:10],
        "series_performance": series_summary,
        "series_needing_shorts_coverage": missing_shorts_series,
        "thumbnail_refresh_candidates": refresh_candidates,
        "recommendations": [
            "Prioritize Boss & Elite Challenge names in episode titles (Action/Boss Priority Ranker active).",
            "Shorts average 9x-55x higher views than long-form episodes; maintain daily 12:00 PM EST Shorts cadence.",
            "Cut vertical Shorts for series with 0 Shorts coverage (Crimson Desert, Assassin's Creed Valhalla, Cyberpunk 2077, Dying Light 2).",
            "Split long sessions into dynamic ~30-minute episodes (22-38m window, 43m ceiling) along Quest/Scene transitions to maximize APV% and Suggested Video impressions."
        ]
    }
    tmp_rep = f"{REPORT_FILE}.tmp.{os.getpid()}"
    with open(tmp_rep, "w") as f:
        json.dump(report_payload, f, indent=2)
    os.replace(tmp_rep, REPORT_FILE)

    peak_ny_hours = compute_peak_publish_hours_ny(video_stats)
    write_channel_growth_signals_and_brief(report_payload, retention_curves=retention_curves, peak_ny_hours=peak_ny_hours)

    print(f"\nPerformance optimization report saved: {REPORT_FILE}")

    if "--auto-optimize" in sys.argv:
        optimize_channel_playlists(service)
        auto_rescue_low_velocity_videos(service, refresh_candidates[:2])
        rotate_featured_channel_trailer(service, sorted_by_velocity)
        retroactive_multilang_localize_top_videos(service, sorted_by_velocity[:6], max_updates=3)

    return report_payload


def _get_default_service():
    for t_name, s in get_services():
        try:
            resp = s.channels().list(id=OFFICIAL_CHANNEL_ID, part="id").execute()
            if resp.get("items"):
                return s
        except Exception:
            continue
    services = get_services()
    return services[0][1] if services else None


def rotate_featured_channel_trailer(service=None, sorted_by_velocity=None):
    """
    Automatically sets the channel's Featured Trailer for New Visitors (`unsubscribedTrailer`)
    to the #1 highest-velocity video and ensures channel-level SEO keywords are optimized.
    """
    if service is None:
        service = _get_default_service()
    if service is None:
        return
    if not sorted_by_velocity:
        report_file = os.path.join(BASE_DIR, "analytics_performance_report.json")
        if os.path.exists(report_file):
            try:
                with open(report_file) as rf:
                    rep = json.load(rf)
                sorted_by_velocity = rep.get("top_videos_by_velocity", [])
            except Exception:
                sorted_by_velocity = []
    if not sorted_by_velocity:
        return
    # Prefer highest-velocity public Grand Theft Auto VI long-form episode (>=2 views/day), else overall #1 long-form leader
    long_form_leaders = [v for v in sorted_by_velocity if not v.get("is_short")]
    gta_leaders = [
        v for v in long_form_leaders
        if any(k in str(v.get("title") or "").lower() for k in ("grand theft auto vi", "gta vi", "gta 6"))
        and float(v.get("views_per_day") or 0.0) >= 2.0
    ]
    leader = gta_leaders[0] if gta_leaders else (long_form_leaders[0] if long_form_leaders else sorted_by_velocity[0])
    target_vid_id = leader["video_id"]

    try:
        ch_res = service.channels().list(id=OFFICIAL_CHANNEL_ID, part="brandingSettings").execute()
        items = ch_res.get("items", [])
        if not items:
            return
        branding = items[0].get("brandingSettings", {})
        ch_cfg = branding.setdefault("channel", {})
        cur_trailer = ch_cfg.get("unsubscribedTrailer", "")
        cur_keywords = ch_cfg.get("keywords", "")

        clean_keywords = (
            '"The Silent Game Archive" "No Commentary" "4K 60FPS Gameplay" '
            '"Full Game Playthrough" "Grand Theft Auto VI" "GTA VI" "GTA 6" '
            '"Call of Duty Modern Warfare 4" "DMZ" "AFK Journey" "The Witcher 3" '
            '"Cyberpunk 2077" "Marvel Rivals" "Crimson Desert" "120FPS Mobile Gameplay"'
        )
        if cur_trailer != target_vid_id or "walkthrough" in cur_keywords.lower() or "grand theft auto vi" not in cur_keywords.lower() or not cur_keywords:
            ch_cfg["unsubscribedTrailer"] = target_vid_id
            ch_cfg["keywords"] = clean_keywords
            if "description" in ch_cfg:
                ch_cfg["description"] = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", ch_cfg["description"])
            service.channels().update(
                part="brandingSettings",
                body={
                    "id": OFFICIAL_CHANNEL_ID,
                    "brandingSettings": branding
                }
            ).execute()
            try:
                from quota_ledger import QuotaLedger
                ql = QuotaLedger()
                t_name, _ = ql.select_token("update")
                if t_name:
                    ql.record_usage(t_name, "update")
            except Exception:
                pass
            print(f"🏆 [HOMEPAGE ROTATOR] Set Channel Featured Trailer to breakout leader: '{leader['title']}' ({target_vid_id} — {leader['views_per_day']} views/day)")
        else:
            print(f"🏆 [HOMEPAGE ROTATOR] Channel Featured Trailer already locked on leader: '{leader['title']}' ({target_vid_id})")
    except Exception as e:
        print(f"[HOMEPAGE ROTATOR NOTE] {e}")


FLAGSHIP_HOMEPAGE_PLAYLISTS = [
    "PLS0Rl7paVxB0",                      # Grand Theft Auto VI
    "PLCroiscNGaGQ",                      # Call of Duty: MW4 (DMZ & MP)
    "PLfbXkLd7HSzY",                      # AFK Journey
    "PLDqNA5KeNnsU",                      # The Witcher 3
    "PLI_33jKpBThs8wCPEtIxqfnk8L6efTstn", # Cyberpunk 2077
    "PLI_33jKpBThvcMn3ynFudEy7HWFTH1sci", # Spider-Man 2
    "PLI_33jKpBThsbEiPvg5uvBjG0KAbLHA1o", # Crimson Desert
    "PLF15mCKZXT4k",                      # Poppy Playtime
    "PLX412COBVGCM",                      # It Takes Two
]


def sync_homepage_channel_sections(service=None, dry_run: bool = False) -> dict:
    """
    Ensures the channel homepage prioritizes flagship playthrough playlists (GTA VI,
    CoD MW4 DMZ, AFK Journey) in the Featured multi-playlist shelf and dedicated single-playlist
    shelves while respecting YouTube's hard cap of 10 homepage sections.
    """
    if service is None:
        service = _get_default_service()
    if service is None:
        return {"status": "no_service", "updated_multi": False, "inserted_single": [], "total_sections": 0}

    try:
        cs_res = service.channelSections().list(
            part="snippet,contentDetails",
            channelId=OFFICIAL_CHANNEL_ID,
        ).execute()
        try:
            from quota_ledger import QuotaLedger
            ql = QuotaLedger()
            t_name, _ = ql.select_token("list")
            if t_name:
                ql.record_usage(t_name, "list")
        except Exception:
            pass

        items = cs_res.get("items", []) or []
        updated_multi = False
        inserted_single = []

        # 1. Update multipleplaylists shelf if needed
        multi_sec = next((it for it in items if (it.get("snippet") or {}).get("type") == "multipleplaylists"), None)
        if multi_sec:
            cur_pls = list((multi_sec.get("contentDetails") or {}).get("playlists") or [])
            needs_multi_update = (
                cur_pls[:3] != FLAGSHIP_HOMEPAGE_PLAYLISTS[:3]
                or "PLS0Rl7paVxB0" not in cur_pls
                or "PLCroiscNGaGQ" not in cur_pls
            )
            if needs_multi_update:
                if not dry_run:
                    snip = dict(multi_sec.get("snippet") or {})
                    body = {
                        "id": multi_sec["id"],
                        "snippet": {
                            "type": "multipleplaylists",
                            "title": snip.get("title") or "Featured 4K 60FPS & 120FPS Playthrough Archives",
                            "position": snip.get("position", 1),
                        },
                        "contentDetails": {
                            "playlists": FLAGSHIP_HOMEPAGE_PLAYLISTS[:10],
                        },
                    }
                    service.channelSections().update(part="snippet,contentDetails", body=body).execute()
                    try:
                        from quota_ledger import QuotaLedger
                        ql = QuotaLedger()
                        t_name, _ = ql.select_token("update")
                        if t_name:
                            ql.record_usage(t_name, "update")
                    except Exception:
                        pass
                updated_multi = True
                print(f"📺 [HOMEPAGE SHELVES] Updated Featured multi-playlist shelf with GTA VI & CoD MW4 lead!")

        # 2. Ensure dedicated singleplaylist shelves for GTA VI, CoD MW4, AFK Journey (respecting 10-section cap)
        existing_single_pls = {
            pl
            for it in items
            if (it.get("snippet") or {}).get("type") == "singleplaylist"
            for pl in ((it.get("contentDetails") or {}).get("playlists") or [])
        }
        total_sections = len(items)
        for target_pid in FLAGSHIP_HOMEPAGE_PLAYLISTS[:3]:
            if target_pid in existing_single_pls:
                continue
            if total_sections >= 10:
                break
            if not dry_run:
                service.channelSections().insert(
                    part="snippet,contentDetails",
                    body={
                        "snippet": {"type": "singleplaylist"},
                        "contentDetails": {"playlists": [target_pid]},
                    },
                ).execute()
                try:
                    from quota_ledger import QuotaLedger
                    ql = QuotaLedger()
                    t_name, _ = ql.select_token("update")
                    if t_name:
                        ql.record_usage(t_name, "update")
                except Exception:
                    pass
            inserted_single.append(target_pid)
            total_sections += 1
            print(f"📺 [HOMEPAGE SHELVES] Added dedicated single-playlist shelf for {target_pid}!")

        return {
            "status": "dry_run" if dry_run else "ok",
            "updated_multi": updated_multi,
            "inserted_single": inserted_single,
            "total_sections": total_sections,
        }
    except Exception as e:
        print(f"[HOMEPAGE SHELVES NOTE] {e}")
        return {"status": "error", "error": str(e)[:180], "updated_multi": False, "inserted_single": [], "total_sections": 0}


def retroactive_multilang_localize_top_videos(service, top_videos, max_updates=3):
    """
    Ensures the highest-velocity videos on the channel have 6-language global metadata
    localizations (ES, PT-BR, DE, FR, JA, KO) attached via `videos.update`.
    """
    from subtitle_generator import build_multilang_localizations
    updated = 0
    for v in top_videos:
        if updated >= max_updates:
            break
        vid_id = v.get("video_id")
        if not vid_id:
            continue
        try:
            v_res = service.videos().list(part="snippet,localizations", id=vid_id).execute()
            items = v_res.get("items", [])
            if not items:
                continue
            item = items[0]
            existing_locs = item.get("localizations", {})
            if len(existing_locs) >= 5:
                continue
            snip = item["snippet"]
            title = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("title", ""))
            desc = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("description", ""))
            game_base = title.split(" - ")[0].strip()
            p_m = re.search(r"Part\s*(\d+)", title, re.I)
            part_no = int(p_m.group(1)) if p_m else 1
            is_mob = "afk journey" in title.lower()
            locs = build_multilang_localizations(title, desc, game_base, part_num=part_no, is_mobile=is_mob)
            snip["title"] = title[:100]
            snip["description"] = desc
            snip["defaultLanguage"] = "en"
            snip["defaultAudioLanguage"] = "en"
            service.videos().update(
                part="snippet,localizations",
                body={
                    "id": vid_id,
                    "snippet": snip,
                    "localizations": locs
                }
            ).execute()
            updated += 1
            print(f"🌍 [GLOBAL SEO] Added 6-language localizations (ES/PT-BR/DE/FR/JA/KO) to '{title[:45]}' ({vid_id})")
        except Exception as e:
            print(f"[GLOBAL SEO NOTE] {vid_id}: {e}")


def optimize_channel_playlists(service=None):
    """
    Audits official channel playlists and ensures every playlist title & description
    is search-optimized with 0% forbidden terms ('walkthrough').
    """
    if service is None:
        service = _get_default_service()
    if service is None:
        return
    try:
        pl_res = service.playlists().list(mine=True, part="snippet", maxResults=50).execute()
        updated = 0
        for pl in pl_res.get("items", []):
            pl_id = pl["id"]
            snip = pl["snippet"]
            title = snip.get("title", "")
            desc = snip.get("description", "")
            clean_title = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", title)
            clean_desc = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", desc)
            if not clean_desc or len(clean_desc.strip()) < 40:
                game_base = clean_title.split("|")[0].split("-")[0].replace("Playthrough", "").replace("Full", "").strip()
                is_mob = "afk" in game_base.lower()
                fmt_str = "Native Mobile 120FPS" if is_mob else "4K 60FPS Ultra Settings"
                clean_desc = (
                    f"Complete {game_base} Playthrough Archive in {fmt_str} with strictly No Commentary. "
                    f"Includes all story quests, boss showdowns, chapters, and broadcast EBU R128 audio — "
                    f"preserved by The Silent Game Archive."
                )
            if clean_title != title or clean_desc != desc:
                service.playlists().update(
                    part="snippet",
                    body={
                        "id": pl_id,
                        "snippet": {
                            "title": clean_title[:150],
                            "description": clean_desc[:4900]
                        }
                    }
                ).execute()
                updated += 1
                print(f"✅ Optimized Playlist SEO: '{clean_title}' ({pl_id})")
        print(f"[PLAYLIST OPTIMIZER] Audited {len(pl_res.get('items', []))} playlists; upgraded {updated}.")
    except Exception as e:
        print(f"[PLAYLIST OPTIMIZER NOTE] {e}")


def auto_rescue_low_velocity_videos(service, candidates):
    """
    Automatically refreshes tags and descriptions on low-velocity catalog videos
    (live >= 7 days with < 5 views) using the 20-tag SEO engine.
    """
    for cand in candidates:
        vid_id = cand.get("video_id")
        if not vid_id:
            continue
        try:
            v_res = service.videos().list(part="snippet", id=vid_id).execute()
            items = v_res.get("items", [])
            if not items:
                continue
            snip = items[0]["snippet"]
            title = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("title", ""))
            desc = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", snip.get("description", ""))
            tags = snip.get("tags", [])
            game_base = title.split(" - ")[0].strip()
            extra_tags = [
                game_base,
                f"{game_base} Playthrough",
                f"{game_base} Gameplay",
                f"{game_base} No Commentary",
                "4K 60FPS Gameplay",
                "No Commentary Playthrough",
                "Full Game Playthrough",
                "The Silent Game Archive"
            ]
            merged_tags = []
            seen = set()
            total_len = 0
            for t in tags + extra_tags:
                tc = re.sub(r"(?i)\bwalk[- ]?through\b", "Playthrough", str(t)).strip()
                if tc and tc.lower() not in seen and (total_len + len(tc) + 2 <= 450):
                    seen.add(tc.lower())
                    merged_tags.append(tc)
                    total_len += len(tc) + 2
            if len(merged_tags) > len(tags) or title != snip.get("title"):
                snip["title"] = title[:100]
                snip["description"] = desc
                snip["tags"] = merged_tags
                service.videos().update(part="snippet", body={"id": vid_id, "snippet": snip}).execute()
                print(f"🚀 [CTR/SEO RESCUE] Upgraded tags ({len(tags)} -> {len(merged_tags)}) on '{title}' ({vid_id})")
        except Exception as e:
            print(f"[CTR/SEO RESCUE NOTE] {vid_id}: {e}")


def compute_peak_publish_hours_ny(video_stats: list) -> list:
    """
    Buckets public long-form videos onto the channel's 4 NY daily release anchors
    (9, 13, 17, 21) and ranks them by median velocity + watch-time score.
    Falls back cleanly to `[17, 13, 21, 9]` when sample data is sparse (<4).
    """
    import statistics
    import zoneinfo
    from datetime import datetime

    default_order = [17, 13, 21, 9]
    tz_ny = zoneinfo.ZoneInfo("America/New_York")
    buckets = {h: [] for h in default_order}
    valid_samples = 0

    for v in video_stats or []:
        if v.get("is_short"):
            continue
        pub_str = v.get("published_at")
        if not pub_str:
            continue
        try:
            pub_dt = datetime.fromisoformat(str(pub_str).replace("Z", "+00:00")).astimezone(tz_ny)
            nearest_anchor = min(default_order, key=lambda a: abs(pub_dt.hour - a))
            score = float(v.get("views_per_day", 0.0) or 0.0) + float(v.get("watch_minutes", 0.0) or 0.0) * 0.05
            buckets[nearest_anchor].append(score)
            valid_samples += 1
        except Exception:
            continue

    if valid_samples < 4:
        return default_order

    scored = []
    for idx_d, h in enumerate(default_order):
        vals = buckets[h]
        med = statistics.median(vals) if vals else 0.0
        scored.append((med, -idx_d, h))
    scored.sort(reverse=True)
    return [x[2] for x in scored]


def write_channel_growth_signals_and_brief(report: dict, retention_curves: dict = None, peak_ny_hours: list = None) -> dict:
    """
    Persists closed-loop growth signals (`channel_growth_signals.json`) read by
    `shorts_manager.py` and `video_folder_watcher.py`, plus a human-readable
    `weekly_channel_brief.md` report with 0% forbidden terms.
    """
    from datetime import datetime, timezone

    now_iso = datetime.now(timezone.utc).isoformat()
    stats = report.get("channel_stats") or {}
    totals = report.get("analytics_v2_channel_totals") or {}
    ret_map = retention_curves or report.get("retention_autopsy_curves") or {}
    peaks = peak_ny_hours or [17, 13, 21, 9]

    total_views = max(1, int(stats.get("viewCount") or totals.get("views") or 0))
    total_subs = int(stats.get("subscriberCount") or 0)
    subs_per_1k = round((total_subs / float(total_views)) * 1000.0, 2)

    series_perf = report.get("series_performance") or {}
    winner_candidates = []
    for s_name, sb in series_perf.items():
        if not s_name or "#shorts" in s_name.lower():
            continue
        lf_cnt = int(sb.get("long_form_videos", 0) or 0)
        sh_cnt = int(sb.get("shorts_videos", 0) or 0)
        # Skip raw standalone Short titles that got keyed by title instead of game name
        if lf_cnt == 0 and len(s_name) > 28:
            continue
        score = float(sb.get("watch_minutes", 0.0) or 0.0) + float(sb.get("total_views", 0) or 0) * 0.25
        winner_candidates.append((score, s_name, lf_cnt, sh_cnt))
    winner_candidates.sort(reverse=True)
    winner_series = [w[1] for w in winner_candidates[:8]]

    ret_30_vals = [float(c.get("ret_30s_proxy_pct", 0.0)) for c in ret_map.values() if c.get("ret_30s_proxy_pct")]
    avg_30s_ret = round(sum(ret_30_vals) / len(ret_30_vals), 1) if ret_30_vals else None

    studio_backlog = {"pending_endscreens": 0, "pending_related_shorts": 0, "pending_comment_pins": 0, "pending_community_polls": 0}
    try:
        from youtube_studio_auditor import _count_pending_studio_actions
        studio_backlog = _count_pending_studio_actions()
    except Exception:
        pass

    signals = {
        "updated_at": now_iso,
        "winner_series": winner_series,
        "peak_ny_hours": peaks,
        "avg_30s_retention_pct": avg_30s_ret,
        "subs_per_1k_views": subs_per_1k,
        "studio_backlog": studio_backlog,
        "series_needing_shorts": report.get("series_needing_shorts_coverage") or [],
    }
    tmp_sig = f"{GROWTH_SIGNALS_FILE}.tmp.{os.getpid()}"
    with open(tmp_sig, "w") as sf:
        json.dump(signals, sf, indent=2)
    os.replace(tmp_sig, GROWTH_SIGNALS_FILE)

    # Render weekly_channel_brief.md (0% forbidden terms)
    top_wt = (report.get("top_videos_by_watch_time") or [])[:5]
    top_vel = (report.get("top_videos_by_velocity") or [])[:5]
    brief_lines = [
        "# Silent Game Archive — Weekly Channel Growth Brief",
        f"_Generated: {now_iso[:19]} UTC_",
        "",
        "## 1. Core Channel Scorecard",
        f"- **Total Views:** {total_views:,}",
        f"- **Subscribers:** {total_subs:,} (**{subs_per_1k} subs / 1,000 views**)",
        f"- **Watch Time (Analytics v2):** {totals.get('estimated_hours_watched', 0)} hrs | **Channel Avg Retention:** {totals.get('average_view_percentage', 0)}%",
        f"- **30-Second Hold Proxy (Long-Form Sample):** {f'{avg_30s_ret}%' if avg_30s_ret is not None else 'Sampling pending'}",
        f"- **Peak NY Release Hours (Ranked):** {', '.join(f'{h:02d}:00 ET' for h in peaks)}",
        "",
        "## 2. Top Watch-Time Episodes",
    ]
    for idx_w, vw in enumerate(top_wt, 1):
        t_clean = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", str(vw.get("title", "")))
        brief_lines.append(f"{idx_w}. **{t_clean}** — {vw.get('watch_minutes', 0)} mins watched | AVD {vw.get('avd_min', 0)}m ({vw.get('retention_pct', 0)}%)")

    brief_lines.extend(["", "## 3. Highest Velocity Releases (Views/Day)"])
    for idx_v, vv in enumerate(top_vel, 1):
        t_clean = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", str(vv.get("title", "")))
        brief_lines.append(f"{idx_v}. **{t_clean}** — {vv.get('views_per_day', 0)} views/day ({vv.get('views', 0)} total)")

    brief_lines.extend([
        "",
        "## 4. Studio Execution Backlog",
        f"- Unapplied End-Screen Blueprints: `{studio_backlog.get('pending_endscreens', 0)}`",
        f"- Unlinked Shorts Related Videos: `{studio_backlog.get('pending_related_shorts', 0)}`",
        f"- Unpinned Channel Comments: `{studio_backlog.get('pending_comment_pins', 0)}`",
        f"- Pending Community Polls: `{studio_backlog.get('pending_community_polls', 0)}`",
        "",
        "## 5. Closed-Loop Pipeline Feedback Active",
        f"- Prioritized Winner Series (Shorts Scheduler): {', '.join(winner_series[:5]) or 'Standard order'}",
        f"- Adaptive Publish Peak Lead Hour: `{peaks[0]:02d}:00 America/New_York`",
    ])
    brief_text = re.sub(r"(?i)\bwalk[- ]?throughs?\b", "Playthrough", "\n".join(brief_lines) + "\n")
    tmp_br = f"{WEEKLY_BRIEF_FILE}.tmp.{os.getpid()}"
    with open(tmp_br, "w") as bf:
        bf.write(brief_text)
    os.replace(tmp_br, WEEKLY_BRIEF_FILE)
    return signals


def run_weekly_analytics_if_due(min_interval_hours: float = 168.0, force: bool = False) -> dict:
    """
    Runs `analyze_channel_performance()` automatically once per `min_interval_hours` (default 7 days)
    or whenever `force=True` or `channel_growth_signals.json` / `weekly_channel_brief.md` is missing.
    """
    import time
    if (
        not force
        and os.path.exists(REPORT_FILE)
        and os.path.exists(GROWTH_SIGNALS_FILE)
        and os.path.exists(WEEKLY_BRIEF_FILE)
    ):
        age_hours = (time.time() - os.path.getmtime(REPORT_FILE)) / 3600.0
        if age_hours < float(min_interval_hours):
            return {"status": "fresh_skip", "age_hours": round(age_hours, 1)}

    rep = analyze_channel_performance()
    return {
        "status": "updated" if rep else "error",
        "report_file": REPORT_FILE,
        "signals_file": GROWTH_SIGNALS_FILE,
        "brief_file": WEEKLY_BRIEF_FILE,
    }


if __name__ == "__main__":
    import sys
    analyze_channel_performance()


