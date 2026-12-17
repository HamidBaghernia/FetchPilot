"""Run the real gallery-dl CLI/downloader with an offline Instagram extractor."""
import datetime
import sys
import time

from gallery_dl import extractor, main
from gallery_dl.extractor.common import Extractor, Message

base, mode = sys.argv[1:3]
del sys.argv[1:3]


class LocalInstagram(Extractor):
    category = 'instagram'
    subcategory = 'post'
    pattern = r'https://www\.instagram\.com/(?:p|stories)/([^/]+)'

    def items(self):
        data = {'date': datetime.datetime(2026, 12, 16), 'post_id': '1000', 'num': 1, 'media_id': '1001'}
        yield Message.Directory, '', data
        if mode == 'empty':
            return
        yield Message.Url, base + '/first.jpg', dict(data, extension='jpg')
        if mode == 'fail':
            raise RuntimeError('simulated extraction failure after first image')
        if mode == 'slow':
            time.sleep(2)
        yield Message.Url, base + '/second.mp4', dict(data, num=2, media_id='1002', extension='mp4')
        yield Message.Url, base + '/third.png', dict(data, num=3, media_id='1003', extension='png')


extractor.find = lambda url: LocalInstagram.from_url(url)
sys.exit(main())
