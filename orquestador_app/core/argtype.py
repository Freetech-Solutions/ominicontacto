# -*- coding: utf-8 -*-
# Copyright (C) 2018 Freetech Solutions

# This file is part of OMniLeads

# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Lesser General Public License version 3, as published by
# the Free Software Foundation.

# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Lesser General Public License for more details.

# You should have received a copy of the GNU Lesser General Public License
# along with this program.  If not, see http://www.gnu.org/licenses/.
#
import os
from argparse import ArgumentTypeError
from typing import NamedTuple
from urllib.parse import unquote, urlparse

from redis.asyncio import Redis


class Address(NamedTuple):
    host: str
    port: int


def _redis_auth_kwargs(url_username=None, url_password=None):
    """Auth ACL desde env (preferido) o userinfo de la URL."""
    password = os.getenv('REDIS_PASSWORD', '') or (unquote(url_password) if url_password else '')
    if not password:
        return {}
    username = (
        os.getenv('REDIS_USERNAME', '')
        or (unquote(url_username) if url_username else '')
        or 'omnileads'
    )
    return {'username': username, 'password': password}


class RedisServer(NamedTuple):
    address: Address
    username: str | None = None
    password: str | None = None

    def client(self):
        kwargs = {
            'host': self.address.host,
            'port': self.address.port,
            'socket_timeout': 10,
        }
        kwargs.update(_redis_auth_kwargs(self.username, self.password))
        return Redis(**kwargs)


def redis_host(value: str):
    if value:
        url = urlparse(value)
        if url.hostname:
            if url.scheme == "redis":
                return RedisServer(
                    Address(url.hostname, url.port or 6379),
                    username=url.username,
                    password=url.password,
                )
        raise ArgumentTypeError("redisrc formats: redis://host[:port]")
    return None
