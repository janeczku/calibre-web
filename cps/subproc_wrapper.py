# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2018-2019 OzzieIsaacs
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

import sys
import os
import subprocess
import re
import logging
import random
import time


log = logging.getLogger(__name__)


def run_calibredb(command, quotes=(), env=None, newlines=True):
    for attempt in range(5):
        # process_open adds quotes in place on Windows; every attempt needs a fresh list.
        with process_open(list(command), quotes, env, newlines=newlines) as process:
            stdout, stderr = process.communicate()
            result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        error = stderr.decode('utf-8', errors='replace') if isinstance(stderr, bytes) else stderr
        if result.returncode == 0 or not error or \
                'Another calibre program such as' not in error or \
                'is running' not in error:
            return result
        if attempt == 4:
            log.error("calibredb %s still blocked by another Calibre process after 5 attempts", command[1])
            return result
        delay = 0.5 * (2 ** attempt) + random.uniform(0, 0.5)
        log.warning("calibredb %s blocked by another Calibre process; retry %d/4 in %.2fs",
                    command[1], attempt + 1, delay)
        time.sleep(delay)


def process_open(command, quotes=(), env=None, sout=subprocess.PIPE, serr=subprocess.PIPE, newlines=True):
    # linux py3.x no encode and as list without quotes no empty element for parameters
    # windows py 3.x no encode and as string with quotes empty element for parameters is okay
    # separate handling for windows and linux
    if os.name == 'nt':
        for key, element in enumerate(command):
            if key in quotes:
                command[key] = '"' + element + '"'
        exc_command = " ".join(command)
    else:
        exc_command = [x for x in command]

    return subprocess.Popen(exc_command, shell=False, stdout=sout, stderr=serr, universal_newlines=newlines, env=env) # nosec


def process_wait(command, serr=subprocess.PIPE, pattern=""):
    # Run command, wait for process to terminate, and return an iterator over lines of its output.
    newlines = os.name != 'nt'
    ret_val = ""
    p = process_open(command, serr=serr, newlines=newlines)
    p.wait()
    for line in p.stdout.readlines():
        if isinstance(line, bytes):
            line = line.decode('utf-8', errors="ignore")
        match = re.search(pattern, line, re.IGNORECASE)
        if match and ret_val == "":
            ret_val = match
            break
    p.stdout.close()
    p.stderr.close()
    return ret_val
