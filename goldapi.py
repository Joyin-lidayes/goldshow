import re
import json
from urllib.parse import quote_plus
import requests


DEFAULT_URL = (
	"https://api.jijinhao.com/realtime/quotejs.htm?codes={codes}&currentPage=1&pageSize=11&_={ts}"
)


def fetch_raw(codes, ts=None, headers=None, timeout=10):
	"""Fetch raw JS response from API.

	codes: iterable of code strings, e.g. ["JO_9753","JO_60956",...]
	headers: optional dict. If not provided, required User-Agent and Referer are set.
	returns: response text
	"""
	codes_param = quote_plus(','.join(codes))
	if ts is None:
		ts = "1776154336320"
	url = DEFAULT_URL.format(codes=codes_param, ts=ts)
	if headers is None:
		headers = {
			'User-Agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Mobile Safari/537.36 Edg/146.0.0.0',
			'Referer': 'https://m.cngold.org/'
		}
	resp = requests.get(url, headers=headers, timeout=timeout)
	resp.raise_for_status()
	return resp.text


def parse_quot_str(js_text):
	"""Parse the JS variable `var quot_str = [...]` and return Python object.

	Returns list/dict structure parsed from JSON inside the JS.
	Raises ValueError if not found or JSON invalid.
	"""
	m = re.search(r"var\s+quot_str\s*=\s*(\[.*\])\s*;?", js_text, re.S)
	if not m:
		# sometimes there's no var keyword, try to find first array
		m = re.search(r"(\[\s*\{.*\}\s*\])", js_text, re.S)
	if not m:
		raise ValueError('quot_str JSON not found in response')
	json_text = m.group(1)
	try:
		return json.loads(json_text)
	except Exception as e:
		raise ValueError('failed to parse JSON from quot_str: %s' % e)


def get_quotes(codes, ts=None, headers=None, timeout=10):
	"""Fetch and parse quotes. Returns parsed Python object (list).

	codes: list/iterable of code strings.
	"""
	raw = fetch_raw(codes, ts=ts, headers=headers, timeout=timeout)
	return parse_quot_str(raw)


def find_by_code(parsed, code):
	"""From parsed `quot_str` data find the quote dict for given q124 code.

	Returns the `quote` dict or None if not found.
	"""
	if not parsed:
		return None
	# parsed is expected to be a list with one object that has 'data'
	for top in parsed:
		data = top.get('data') if isinstance(top, dict) else None
		if not data:
			continue
		for item in data:
			q = item.get('quote')
			if not q:
				continue
			if q.get('q124') == code:
				return q
	return None


if __name__ == '__main__':
	# 简单示例
	codes = [
		'JO_9753','JO_60956','JO_9754','JO_71','JO_70','JO_76',
		'JO_74','JO_75','JO_72','JO_73','JO_9751','JO_9752'
	]
	try:
		parsed = get_quotes(codes)
		# 输出每个 code 的 q64(最新价) 和 q59(时间)
		for top in parsed:
			for item in top.get('data', []):
				q = item.get('quote')
				if not q:
					continue
				code = q.get('q124')
				price = q.get('q64')
				ts = q.get('q59')
				print(code, price, ts)
	except Exception as e:
		print('error:', e)

