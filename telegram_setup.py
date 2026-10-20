"""Private-chat setup. Sends no messages or webhook changes; never logs tokens."""
import getpass
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.request


class SetupError(Exception):
    def __init__(self,code):
        self.code=code
        super().__init__(code)


def lookup(token,method,params=None):
    request=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,
        data=json.dumps(params or {}).encode(),headers={'Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(request,timeout=15) as response:data=json.load(response)
    except urllib.error.HTTPError as e:raise SetupError('HTTP_'+str(e.code)) from None
    except (TimeoutError,urllib.error.URLError,OSError):raise SetupError('NETWORK_CONNECTION') from None
    except (ValueError,TypeError):raise SetupError('INVALID_RESPONSE') from None
    if not isinstance(data,dict) or data.get('ok') is not True:
        code=data.get('error_code') if isinstance(data,dict) else None
        raise SetupError('HTTP_'+str(code) if isinstance(code,int) else 'INVALID_RESPONSE')
    return data['result']


def matching_chats(updates,challenge):
    chats=set()
    for update in updates:
        msg=update.get('message') or {};chat=msg.get('chat') or {};sender=msg.get('from') or {}
        if (chat.get('type')=='private' and str(msg.get('text','')).strip()==challenge
            and sender.get('id')==chat.get('id') and not sender.get('is_bot')
            and isinstance(chat.get('id'),int) and chat['id']>0):chats.add(chat['id'])
    return chats


def main():
    print('MIRI TELEGRAM SETUP v2 - this helper sends no messages.')
    try:
        token=os.getenv('TELEGRAM_BOT_TOKEN','').strip() or getpass.getpass('Bot token (hidden): ').strip()
        if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]{20,}',token):raise SetupError('TOKEN_FORMAT')
        bot=lookup(token,'getMe');print('Bot verified: @'+bot['username'])
        if lookup(token,'getWebhookInfo').get('url'):raise SetupError('WEBHOOK_ACTIVE')
        challenge='/miri_setup_'+secrets.token_hex(4)
        print('\nKeep this window open. In the private Telegram chat with @'+bot['username']+', send:')
        print('\n'+challenge+'\n')
        print('Send that exact message now (not /start). Waiting up to 60 seconds...')
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            updates=lookup(token,'getUpdates',{'timeout':0,'limit':100,'allowed_updates':['message']})
            chats=matching_chats(updates,challenge)
            if len(chats)>1:raise SetupError('MULTIPLE_CHATS')
            if chats:
                print('\nSUCCESS - private chat ID:',next(iter(chats)))
                print('Confirm this is your own private bot chat. In Render Environment add:')
                print('TELEGRAM_CHAT_ID = the number above')
                print('TELEGRAM_ALERTS_ENABLED = true')
                print('Keep TELEGRAM_BOT_TOKEN as already configured, then save/redeploy.')
                return 0
            if len(updates)>=100:raise SetupError('UPDATE_BACKLOG')
            time.sleep(2)
        raise SetupError('NO_SETUP_MESSAGE')
    except SetupError as e:
        reasons={
          'TOKEN_FORMAT':'Paste only the complete BotFather token, without quotes or extra words.',
          'HTTP_401':'Telegram rejected this token. Copy it again from BotFather.',
          'HTTP_404':'Telegram did not recognize this bot/token. Check the complete token.',
          'HTTP_403':'Telegram denied access to this bot. Check that it is your personal bot.',
          'HTTP_409':'Another program is polling this bot. Close other helper windows and bot programs, then retry.',
          'HTTP_429':'Telegram is rate-limiting requests. Wait one minute, then retry.',
          'NETWORK_CONNECTION':'This computer could not reach Telegram. Check the connection, VPN/proxy or firewall, then retry.',
          'WEBHOOK_ACTIVE':'This bot has a webhook for another service. Nothing was changed. Use a dedicated MIRI bot or remove that integration yourself.',
          'MULTIPLE_CHATS':'The setup code appeared in multiple private chats. No recipient was selected.',
          'UPDATE_BACKLOG':'The bot returned 100 older queued updates. Nothing was deleted. Resolve the backlog or use a fresh dedicated MIRI bot.',
          'NO_SETUP_MESSAGE':'The exact setup code was not received. Reopen the helper and send its new code to the verified @bot while it waits.',
          'INVALID_RESPONSE':'Telegram returned an unexpected response. Retry shortly.'}
        print('\nSETUP ERROR ['+e.code+']: '+reasons.get(e.code,'Telegram could not complete the lookup. Retry shortly.'))
        return 1
    except (KeyboardInterrupt,EOFError):
        print('\nSetup cancelled. No settings were changed.');return 1
    except Exception:
        print('\nSETUP ERROR [UNEXPECTED_RESPONSE]: Could not read the response. No token or raw response was logged.');return 1


if __name__=='__main__':raise SystemExit(main())
