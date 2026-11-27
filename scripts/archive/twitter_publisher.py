#!/usr/bin/env python3
import os
import json

def publish_tweet(tweet_text, image_path=None):
    api_key = os.environ.get("TWITTER_API_KEY")
    api_secret = os.environ.get("TWITTER_API_SECRET")
    access_token = os.environ.get("TWITTER_ACCESS_TOKEN")
    access_secret = os.environ.get("TWITTER_ACCESS_SECRET")
    
    if not (api_key and api_secret and access_token and access_secret):
        print("[TWITTER PUBLISHER NOTE] Twitter API keys not found in environment.")
        print("To enable auto-tweeting, set TWITTER_API_KEY, TWITTER_API_SECRET, TWITTER_ACCESS_TOKEN, and TWITTER_ACCESS_SECRET.")
        print("Social post copy and promo graphics are ready in ./social_media_packages/ for manual posting.")
        return False
        
    try:
        import tweepy
        auth = tweepy.OAuth1UserHandler(api_key, api_secret, access_token, access_secret)
        api = tweepy.API(auth)
        client = tweepy.Client(
            consumer_key=api_key,
            consumer_secret=api_secret,
            access_token=access_token,
            access_token_secret=access_secret
        )
        
        media_id = None
        if image_path and os.path.exists(image_path):
            media = api.media_upload(image_path)
            media_id = media.media_id
            
        if media_id:
            res = client.create_tweet(text=tweet_text, media_ids=[media_id])
        else:
            res = client.create_tweet(text=tweet_text)
            
        print(f"SUCCESS: Tweet published live to X/Twitter! Tweet ID: {res.data['id']}")
        return True
    except Exception as e:
        print(f"Twitter publishing error: {e}")
        return False

if __name__ == "__main__":
    publish_tweet("Testing Twitter publisher module...")
