import json
import logging
import time

from odoo.exceptions import UserError

from .facebook import FacebookProvider

_logger = logging.getLogger(__name__)

# Instagram's limits on product tags, per image / video and per post.
MAX_TAGS_PER_MEDIA = 5
MAX_TAGS_PER_POST = 20


class InstagramProvider(FacebookProvider):
    """Instagram professional accounts, through the Instagram Graph API with Facebook Login
    (each Instagram account is linked to a Facebook Page)."""
    code = 'instagram'
    label = 'Instagram'
    default_scopes = ('instagram_basic instagram_content_publish instagram_manage_comments '
                      'instagram_manage_insights pages_show_list pages_read_engagement business_management')
    setup_notes = (
        'Instagram professional (Business or Creator) accounts are reached through the Facebook '
        'Page they are linked to. Create a Business app at developers.facebook.com with the '
        '"Instagram" and "Facebook Login for Business" products, add the OAuth Redirect URI below, '
        'and copy the App ID and App Secret here. Images and videos are fetched by Instagram from '
        'this database\'s public URL, so it must be reachable from the internet.'
    )
    supports_delete = False
    supports_product_tags = True
    product_tag_scopes = ('catalog_management', 'instagram_shopping_tag_products')

    def _scopes(self):
        # Only asked for when product tags are on: Meta refuses the whole sign-in when the app
        # doesn't have one of the permissions it asks for.
        scopes = super()._scopes()
        if self.platform.tag_products:
            current = scopes.split(self.scope_separator)
            scopes = self.scope_separator.join(
                current + [scope for scope in self.product_tag_scopes if scope not in current])
        return scopes

    def discover_channels(self):
        channels = []
        fields_ = ('name,access_token,instagram_business_account'
                   '{id,username,name,profile_picture_url,followers_count}')
        for page in self._pages(fields_):
            ig = page.get('instagram_business_account')
            if not ig:
                continue
            channels.append({
                'external_id': ig['id'],
                'name': ig.get('name') or ig.get('username'),
                'username': ig.get('username'),
                'url': 'https://www.instagram.com/%s' % ig.get('username', ''),
                'image_url': ig.get('profile_picture_url'),
                'follower_count': ig.get('followers_count'),
                'access_token': page.get('access_token'),
            })
        return channels

    def check_post(self, post, channel):
        if not post.attachment_ids:
            raise UserError('Instagram posts need an image or a video - add one to "%s".' % post.name)

    def publish(self, post, channel):
        token = channel._get_access_token()
        ig_id = channel.external_id
        media = post.attachment_ids.filtered(
            lambda a: (a.mimetype or '').startswith(('image/', 'video/')))[:10]
        if not media:
            raise UserError('Instagram posts need an image or a video.')

        product_tags = self._find_product_tags(post, channel, min(MAX_TAGS_PER_MEDIA * len(media), MAX_TAGS_PER_POST))
        try:
            creation_id = self._create_media(post, channel, media, product_tags)
        except UserError as exc:
            if not product_tags:
                raise
            # Nothing is published yet: go without the tags rather than not at all.
            _logger.warning('Instagram refused the product tags of post %s, listing the products in the '
                            'caption instead: %s', post.id, exc)
            creation_id = self._create_media(post, channel, media, {})
        media_id = self._request('POST', '%s/media_publish' % ig_id, token=token,
                                 data={'creation_id': creation_id})['id']
        permalink = self._request('GET', media_id, token=token, params={'fields': 'permalink'}).get('permalink')
        return {'external_id': media_id, 'url': permalink}

    def _find_product_tags(self, post, channel, limit):
        """{product: catalog product ID} for the Featured Products that are approved in the account's
        Instagram Shop, matched by Internal Reference or Barcode (the catalog's Content ID) or else
        by name. Empty when tagging is off or not possible; those products go in the caption."""
        products = post._all_linked('product_ids')
        found = {}
        if not (products and self.platform.tag_products and channel.account_id):
            return found
        ig_id = channel.external_id
        try:
            # The catalog needs the user's token, not the Page's.
            token = channel.account_id._get_access_token()
            account = self._request('GET', ig_id, token=token, params={'fields': 'shopping_product_tag_eligibility'})
            if not account.get('shopping_product_tag_eligibility'):
                return found
            catalogs = self._request('GET', '%s/available_catalogs' % ig_id, token=token).get('data', [])
            for product in products:
                if len(found) >= limit:
                    break
                tag = self._find_catalog_product(product, ig_id, catalogs, token)
                if tag and tag not in found.values():
                    found[product] = tag
        except UserError as exc:
            _logger.warning('Could not look up the featured products of post %s on Instagram: %s', post.id, exc)
        return found

    def _find_catalog_product(self, product, ig_id, catalogs, token):
        variants = product.product_variant_ids
        references = [ref for ref in variants.mapped('default_code') + variants.mapped('barcode') if ref]
        for term in references[:10] + [product.name]:
            for catalog in catalogs:
                items = self._request('GET', '%s/catalog_product_search' % ig_id, token=token, params={
                    'catalog_id': catalog['catalog_id'], 'q': term}).get('data', [])
                for item in items:
                    # A tag for a product that isn't approved would not show on the post.
                    if item.get('review_status') == 'approved' and (
                            item.get('retailer_id') in references
                            or (item.get('product_name') or '').strip().lower() == product.name.strip().lower()):
                        return str(item['product_id'])
        return None

    def _create_media(self, post, channel, media, product_tags):
        """Upload the media, ready to publish, and return its container's ID."""
        token = channel._get_access_token()
        ig_id = channel.external_id
        caption = self._post_text(post, channel, tagged=post.env['product.template'].union(*product_tags))
        tag_ids = list(product_tags.values())

        def container(index, attachment, carousel=False):
            data = {}
            tags = [{'product_id': tag} for tag in tag_ids[index::len(media)]]
            if (attachment.mimetype or '').startswith('video/'):
                data.update({'media_type': 'REELS', 'video_url': self._public_url(attachment)})
            else:
                data['image_url'] = self._public_url(attachment)
                # Images need a position for each tag: spread them over the lower part.
                for position, tag in enumerate(tags, 1):
                    tag.update({'x': round(position / (len(tags) + 1), 2), 'y': 0.75})
            if tags:
                data['product_tags'] = json.dumps(tags)
            if carousel:
                data['is_carousel_item'] = 'true'
            else:
                data['caption'] = caption
            return self._request('POST', '%s/media' % ig_id, token=token, data=data)['id']

        if len(media) == 1:
            creation_id = container(0, media)
        else:
            children = [container(index, item, carousel=True) for index, item in enumerate(media)]
            for child in children:
                self._wait_ready(child, token)
            creation_id = self._request('POST', '%s/media' % ig_id, token=token, data={
                'media_type': 'CAROUSEL', 'children': ','.join(children), 'caption': caption})['id']
        self._wait_ready(creation_id, token)
        return creation_id

    def _wait_ready(self, container_id, token, attempts=30):
        """Videos are processed asynchronously; wait until the container can be published."""
        for _attempt in range(attempts):
            status = self._request('GET', container_id, token=token, params={'fields': 'status_code'})
            code = status.get('status_code')
            if code in (None, 'FINISHED', 'PUBLISHED'):
                return
            if code in ('ERROR', 'EXPIRED'):
                raise UserError('Instagram could not process the media (%s).' % code)
            time.sleep(5)
        raise UserError('Instagram is still processing the media - try publishing again shortly.')

    def fetch_metrics(self, publication):
        token = publication.channel_id._get_access_token()
        data = self._request('GET', publication.external_id, token=token,
                             params={'fields': 'like_count,comments_count'})
        metrics = {'likes_count': data.get('like_count', 0), 'comments_count': data.get('comments_count', 0)}
        try:
            insights = self._request('GET', '%s/insights' % publication.external_id, token=token,
                                     params={'metric': 'views,shares'})
            for item in insights.get('data', []):
                value = (item.get('values') or [{}])[0].get('value', 0)
                if item.get('name') == 'views':
                    metrics['views_count'] = value
                elif item.get('name') == 'shares':
                    metrics['shares_count'] = value
        except UserError:
            pass
        return metrics

    def fetch_comments(self, publication):
        token = publication.channel_id._get_access_token()
        data = self._request('GET', '%s/comments' % publication.external_id, token=token, params={
            'fields': 'id,text,username,timestamp,like_count,hidden,from{id},'
                      'replies{id,text,username,timestamp,like_count,hidden,from{id}}',
            'limit': 100,
        })
        own_id = publication.channel_id.external_id
        result = []

        def convert(c, parent=None):
            return {
                'external_id': c['id'],
                'parent_id': parent,
                'author_name': c.get('username') or 'Instagram user',
                'author_id': (c.get('from') or {}).get('id'),
                'message': c.get('text'),
                'date': self._parse_datetime(c.get('timestamp')),
                'likes': c.get('like_count', 0),
                'is_hidden': bool(c.get('hidden')),
                'is_own': (c.get('from') or {}).get('id') == own_id,
            }

        for c in data.get('data', []):
            result.append(convert(c))
            for reply in (c.get('replies') or {}).get('data', []):
                result.append(convert(reply, c['id']))
        return result

    def reply_comment(self, comment, text):
        token = comment.channel_id._get_access_token()
        target = comment.parent_id.external_id if comment.parent_id else comment.external_id
        result = self._request('POST', '%s/replies' % target, token=token, data={'message': text})
        return {'external_id': result.get('id')}

    def hide_comment(self, comment, hidden):
        token = comment.channel_id._get_access_token()
        self._request('POST', comment.external_id, token=token, data={'hide': 'true' if hidden else 'false'})

    def delete_post(self, publication):
        raise UserError('Instagram does not allow deleting posts through its API - delete it in the Instagram app.')

    def fetch_income(self, channel, date_from, date_to):
        return []
