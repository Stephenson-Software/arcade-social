# @author Daniel McCoy Stephenson
"""The rules, with no HTTP, SQLite, network or clock in them.

    web  ->  core  ->  ports  <-  store.py, saves_store.py, userauth.py, presence.py, ratelimit.py, adapters/

A rule that refuses raises `Refused` with a reason; `web` turns the reason into a status. `Social` in server.py
puts the pieces together. Cloud saves have their rules in saves.py.
"""
