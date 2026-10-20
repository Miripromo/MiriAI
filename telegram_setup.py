"""Read-only helper: get your bot identity/private chat ID, without echoing tokens.

Run locally, or in Render Shell after adding TELEGRAM_BOT_TOKEN. Sends no message
and changes no Telegram settings. Never print raw API responses or secret URLs.
"""
import getpass
import json
import os
import time
import urllib.request


def lookup(token,method,params=None):
    request=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,
        data=json.dumps(params or {}).encode(),headers={'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(request,timeout=15) as response:
        data=json.load(response)
    if data.get('ok') is not True:
        raise ValueError('Telegram rejected the lookup')
    return data['result']


def main():
    token=os.getenv('TELEGRAM_BOT_TOKEN','').strip() or getpass.getpass('Bot token (hidden; do not share it in chat): ').strip()
    try:
        bot=lookup(token,'getMe')
        print('Bot verified: @'+bot['username'])
        updates=lookup(token,'getUpdates',{'timeout':0,'limit':100,'allowed_updates':['message']})
        chats=set()
        for update in updates:
            msg=update.get('message') or {};chat=msg.get('chat') or {};sender=msg.get('from') or {}
            if (chat.get('type')=='private' and str(msg.get('text','')).split(' ')[0]=='/start'
                and sender.get('id')==chat.get('id') and not sender.get('is_bot')
                and 0<=time.time()-msg.get('date',0)<=600):
                chats.add(chat['id'])
        if len(chats)==1:
            print('Recent private /start chat ID:',next(iter(chats)))
            print('Confirm this is your own private bot chat, then copy the ID to TELEGRAM_CHAT_ID in Render.')
        elif chats:
            print('Multiple private chats sent /start recently. No recipient selected.')
            print('Use a new personal bot or wait 10 minutes, then send /start only from your own private chat and rerun.')
        else:
            print('No recent private /start found. Open your bot on your phone, send /start, and rerun within 10 minutes.')
            print('If another bot service/webhook consumes updates, use a new personal bot for MIRI.')
    except Exception:
        print('Telegram lookup failed. Check the token and connection. Use a dedicated personal bot without another webhook/poller.')
        return 1
    return 0


if __name__=='__main__':raise SystemExit(main())
