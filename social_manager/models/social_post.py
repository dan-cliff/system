import logging

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tools import SQL

from .social_ai import (
    PARAM_AI_ANALYSIS, PARAM_AI_RECOMMENDATIONS, ai_analysis_enabled, ai_check, ai_job_action,
    ai_provider_label, ai_recommendations_enabled, ai_request_json, plural,
)

_logger = logging.getLogger(__name__)

# States in which a post can still be edited as a draft.
DRAFT_STATES = ('proposed', 'draft', 'rejected', 'failed')
# Fields that only describe the post's lifecycle; writing them isn't "editing" the post.
LIFECYCLE_FIELDS = {
    'state', 'published_date', 'approved_by_id', 'approval_date', 'rejection_reason',
    'message_follower_ids', 'activity_ids', 'message_ids', 'ai_performance_rank',
    'ai_performance_note', 'ai_ranked_date',
}


class SocialPost(models.Model):
    _name = 'social.post'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'social.ai.view.mixin']
    _description = 'Social Post'
    _order = 'id desc'
    _ai_header_buttons = {
        'action_ai_rank': ai_analysis_enabled,
        'action_ai_recommend': ai_recommendations_enabled,
    }

    name = fields.Char(string='Title', required=True, tracking=True,
                       help='Used as the video title on YouTube and as a reference everywhere else.')
    active = fields.Boolean(default=True, tracking=True)
    message = fields.Text(string='Post Content', tracking=True)
    link_url = fields.Char(string='Link to Share',
                           help='A web page to share in the post. The address of the post itself is '
                                'shown under Link to Post once it is published.')
    product_ids = fields.Many2many(
        'product.template', 'social_post_product_rel', 'post_id', 'product_id', string='Featured Products',
        tracking=True, domain="[('sale_ok', '=', True), '|', ('company_id', '=', False), "
                              "('company_id', 'in', company_ids)]",
        help='Products you sell that this post is about. They are tagged where the platform supports it, and '
             'listed below the content elsewhere, with a link to their shop page when they have one.')
    product_preview = fields.Text(string='Added to the Post', compute='_compute_product_preview')
    post_links = fields.Html(string='Link to Post', compute='_compute_post_links', sanitize=False,
                             help='Opens the published post on each Page / Channel.')
    attachment_ids = fields.Many2many('ir.attachment', 'social_post_attachment_rel', 'post_id',
                                      'attachment_id', string='Images / Videos')
    channel_ids = fields.Many2many('social.channel', 'social_post_channel_rel', 'post_id', 'channel_id',
                                   string='Pages / Channels', tracking=True,
                                   domain="[('company_id', 'in', company_ids)]")
    platform_ids = fields.Many2many('social.platform', string='Platforms', compute='_compute_platform_ids')
    company_ids = fields.Many2many('res.company', 'social_post_company_rel', 'post_id', 'company_id',
                                   string='Companies', required=True, tracking=True,
                                   default=lambda self: self.env.company,
                                   help='The post can go to the Pages / Channels of these companies.')
    # Technical: the one company behind the post's currency and the Actions raised from it.
    company_id = fields.Many2one('res.company', string='Main Company', compute='_compute_company_id',
                                 store=True)
    currency_id = fields.Many2one(related='company_id.currency_id')
    # Technical, for the record rules: every company and Page / Channel of the post. Rules are checked
    # as superuser, so a rule on company_ids or channel_ids would put records the user can't see in
    # the cache the user's own reads share, and opening the post would fail.
    all_company_ids = fields.Many2many('res.company', compute='_compute_all_company_ids', compute_sudo=True,
                                       search='_search_all_company_ids', string='All Companies')
    all_channel_ids = fields.Many2many('social.channel', compute='_compute_all_channel_ids', compute_sudo=True,
                                       search='_search_all_channel_ids', string='All Pages / Channels')
    user_id = fields.Many2one('res.users', string='Author', default=lambda self: self.env.user, tracking=True)

    # Technical workflow state that the code depends on.
    state = fields.Selection([
        ('proposed', 'Proposed'),
        ('draft', 'Draft'),
        ('pending', 'Awaiting Approval'),
        ('scheduled', 'Scheduled'),
        ('posting', 'Publishing'),
        ('posted', 'Posted'),
        ('failed', 'Failed'),
        ('rejected', 'Rejected'),
        ('dismissed', 'Dismissed'),
    ], default=lambda self: 'proposed' if self.env.context.get('social_new_proposal') else 'draft',
        required=True, tracking=True, copy=False, index=True)
    scheduled_date = fields.Datetime(string='Scheduled For', tracking=True, copy=False)
    published_date = fields.Datetime(string='Published On', readonly=True, copy=False)
    approved_by_id = fields.Many2one('res.users', string='Approved By', readonly=True, copy=False)
    approval_date = fields.Datetime(string='Approved On', readonly=True, copy=False)
    rejection_reason = fields.Text(readonly=True, copy=False)

    publication_ids = fields.One2many('social.post.publication', 'post_id', string='Publications')
    comment_ids = fields.One2many('social.comment', 'post_id', string='Comment List')
    income_ids = fields.One2many('social.income', 'post_id', string='Income Entries')

    likes_count = fields.Integer(string='Likes', compute='_compute_metrics', store=True)
    reactions_count = fields.Integer(string='Reactions', compute='_compute_metrics', store=True)
    comments_count = fields.Integer(string='Comments', compute='_compute_metrics', store=True)
    shares_count = fields.Integer(string='Shares', compute='_compute_metrics', store=True)
    views_count = fields.Integer(string='Views', compute='_compute_metrics', store=True)
    engagement_score = fields.Float(string='Engagement Score', compute='_compute_metrics', store=True,
                                    aggregator='avg')
    income_total = fields.Monetary(string='Income', compute='_compute_income', store=True)
    flagged_comment_count = fields.Integer(compute='_compute_flagged_comment_count')
    has_failed_publications = fields.Boolean(compute='_compute_has_failed_publications')
    is_monetised = fields.Boolean(compute='_compute_is_monetised')

    # AI
    is_ai_proposal = fields.Boolean(string='AI Proposal', readonly=True, copy=False)
    event_id = fields.Many2one('social.event', string='Special Event / Release', tracking=True)
    ai_rationale = fields.Text(string='Why the AI Suggests This', copy=False)
    ai_action_items = fields.Text(string='Action Items', copy=False)
    ai_suggested_date = fields.Date(string='Suggested Posting Date', copy=False)
    ai_proposed_date = fields.Datetime(string='Proposed On', readonly=True, copy=False)
    ai_performance_rank = fields.Integer(string='AI Performance Rank', readonly=True, copy=False,
                                         help='1 is the best performing post in the last AI ranking.')
    ai_performance_note = fields.Text(string='AI Performance Insight', readonly=True, copy=False)
    ai_ranked_date = fields.Datetime(string='Ranked On', readonly=True, copy=False)
    ai_analysis_available = fields.Boolean(compute='_compute_ai_flags')
    ai_recommendations_available = fields.Boolean(compute='_compute_ai_flags')

    # Which actions the current user may take, for the form's buttons.
    can_edit = fields.Boolean(compute='_compute_user_rights')
    can_submit = fields.Boolean(compute='_compute_user_rights')
    can_publish = fields.Boolean(compute='_compute_user_rights')
    can_approve = fields.Boolean(compute='_compute_user_rights')
    can_delete = fields.Boolean(compute='_compute_user_rights')

    @api.depends('company_ids')
    def _compute_company_id(self):
        for post in self:
            companies = post._all_linked('company_ids')
            if not post.company_id or post.company_id not in companies:
                post.company_id = companies[:1]

    @api.depends('company_ids')
    def _compute_all_company_ids(self):
        for post in self:
            post.all_company_ids = post._all_linked('company_ids')

    @api.depends('channel_ids')
    def _compute_all_channel_ids(self):
        for post in self:
            post.all_channel_ids = post._all_linked('channel_ids')

    def _search_all_company_ids(self, operator, value):
        return [('company_ids', operator, value)]

    def _search_all_channel_ids(self, operator, value):
        return [('channel_ids', operator, value)]

    @api.onchange('company_ids')
    def _onchange_company_ids(self):
        companies = self.company_ids._origin
        self.channel_ids = self.channel_ids.filtered(lambda c: c._origin.company_id in companies)

    @api.constrains('company_ids', 'channel_ids')
    def _check_companies(self):
        for post in self.sudo():
            companies = post._all_linked('company_ids')
            if not companies:
                raise ValidationError('Choose at least one Company for "%s".' % post.name)
            others = post._all_channels().filtered(lambda c: c.company_id not in companies)
            if others:
                raise ValidationError(
                    '"%s" has Pages / Channels of a company that is not one of its Companies: %s. Add the '
                    'company to the post or remove them.' % (post.name, ', '.join(
                        '%s (%s)' % (c.name, c.company_id.name) for c in others)))

    @api.depends('channel_ids')
    def _compute_platform_ids(self):
        for post in self:
            post.platform_ids = post.channel_ids.platform_id

    @api.depends('publication_ids.likes_count', 'publication_ids.reactions_count',
                 'publication_ids.comments_count', 'publication_ids.shares_count',
                 'publication_ids.views_count', 'publication_ids.engagement_score')
    def _compute_metrics(self):
        for post in self:
            pubs = post.publication_ids
            post.likes_count = sum(pubs.mapped('likes_count'))
            post.reactions_count = sum(pubs.mapped('reactions_count'))
            post.comments_count = sum(pubs.mapped('comments_count'))
            post.shares_count = sum(pubs.mapped('shares_count'))
            post.views_count = sum(pubs.mapped('views_count'))
            post.engagement_score = sum(pubs.mapped('engagement_score'))

    @api.depends('income_ids.amount', 'income_ids.currency_id', 'income_ids.date', 'currency_id')
    def _compute_income(self):
        for post in self:
            # Each Page / Channel earns in its own company's currency.
            post.income_total = sum(
                income.currency_id._convert(income.amount, post.currency_id, post.company_id, income.date)
                for income in post.income_ids)

    def _compute_flagged_comment_count(self):
        for post in self:
            post.flagged_comment_count = len(post.comment_ids.filtered('needs_moderation'))

    @api.depends('publication_ids.state')
    def _compute_has_failed_publications(self):
        for post in self:
            post.has_failed_publications = 'failed' in post.publication_ids.mapped('state')

    @api.depends('publication_ids.state', 'publication_ids.external_url', 'publication_ids.channel_id')
    def _compute_post_links(self):
        link = Markup('<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>')
        for post in self:
            published = post.publication_ids.filtered(
                lambda p: p.state == 'posted' and (p.external_url or '').startswith(('https://', 'http://')))
            links = [link % (p.external_url, p.external_url) for p in published]
            if len(published) > 1:
                links = [Markup('%s: %s') % (p.channel_id.display_name, url) for p, url in zip(published, links)]
            post.post_links = Markup('<br/>').join(links)

    @api.depends('channel_ids.is_monetised')
    def _compute_is_monetised(self):
        for post in self:
            post.is_monetised = any(post.channel_ids.mapped('is_monetised'))

    def _compute_ai_flags(self):
        analysis = ai_analysis_enabled(self.env)
        recommendations = ai_recommendations_enabled(self.env)
        for post in self:
            post.ai_analysis_available = analysis
            post.ai_recommendations_available = recommendations

    @api.depends('channel_ids')
    @api.depends_context('uid')
    def _compute_user_rights(self):
        Channel = self.env['social.channel']
        any_page = Channel._is_social_admin() or self.env.user.social_page_permission
        for post in self:
            channels = post._all_channels()
            post.can_edit = not post._origin or (post.has_access('write') and post._user_can_edit())
            post.can_submit = post.can_edit or post._privilege_covers('create')
            # Without a Page / Channel yet, any Page's permission may turn out to apply.
            post.can_publish = (channels._user_has_level('publish') if channels
                                else any_page or Channel._user_has_app_level('publish'))
            post.can_approve = (channels._user_has_level('approve') if channels
                                else Channel._is_social_admin() or Channel._user_has_app_level('approve'))
            post.can_delete = (post._privilege_covers('unlink')
                               or bool(channels) and channels._user_has_level('delete'))

    @api.depends('product_ids.name', 'company_ids')
    def _compute_product_preview(self):
        for post in self:
            lines = []
            for product in post.product_ids._origin:
                url = post._product_url(product.sudo(), post.company_id)
                lines.append('%s: %s' % (product.name, url) if url else product.name)
            post.product_preview = '\n'.join(lines)

    @api.model
    def _product_url(self, product, company):
        """The address of the product's page in the online shop (of `company` when it has its own), or
        False when eCommerce isn't installed or the product isn't published there."""
        product = product.sudo()
        if 'website_url' not in product._fields or not (product.is_published and product.sale_ok and product.active):
            return False
        Website = self.env['website'].sudo()
        website = product.website_id or company.sudo().website_id or Website.search([], limit=1)
        product = product.with_context(lang=website.default_lang_id.code or self.env.lang)
        return website.get_base_url().rstrip('/') + product.website_url

    # ------------------------------------------------------------------
    # Permissions
    # ------------------------------------------------------------------
    # Two sets of permissions reach a post: the app-wide Posts privileges (own / team / all) and
    # the levels on its Pages / Channels. The record rules open the post when either applies; the
    # checks below decide what a Page level is enough for, which rules can't express.
    def _all_channels(self):
        """The posts' Pages / Channels including the ones the user can't see: a permission on one
        of a post's Pages must not be taken for a permission on all of them."""
        return self._all_linked('channel_ids').filtered('active').sudo(self.env.su)

    def _all_linked(self, name):
        """Every record in the posts' many2many field `name`, as superuser. The cache is no use for
        this: it is shared with the user's own reads, which leave out what the user can't see (e.g.
        a company that isn't switched on)."""
        field = self._fields[name]
        unsaved = self.filtered(lambda p: not isinstance(p.id, int))
        linked = unsaved.sudo()[name]
        saved = self - unsaved
        if saved:
            rows = self.env.execute_query(SQL(
                'SELECT DISTINCT %s FROM %s WHERE %s IN %s', SQL.identifier(field.column2),
                SQL.identifier(field.relation), SQL.identifier(field.column1), tuple(saved.ids)))
            linked |= linked.browse([row[0] for row in rows]).sorted()
        return linked

    def _privilege_covers(self, operation):
        """True when the user's app-wide Posts privileges allow `operation` ('create', 'write' or
        'unlink') on this post, whatever its Pages / Channels."""
        self.ensure_one()
        if self.env.su:
            return True
        user = self.env.user

        def has(permission):
            return user.has_group('social_manager.group_social_post_%s' % permission)
        post = self.sudo()
        mine = not post._origin or user in (post.create_uid | post.user_id)
        if operation == 'unlink':
            return has('delete_all') or (mine and has('delete_own'))
        if has('edit_all'):
            return True
        if mine and (has('edit_own') or has('edit_team') or (operation == 'create' and has('create_only'))):
            return True
        return has('edit_team') and bool(post.filtered_domain([
            '|', ('create_uid.employee_ids', 'child_of', user.employee_ids.ids),
            ('user_id.employee_ids', 'child_of', user.employee_ids.ids)]))

    def _user_can_edit(self, operation='write'):
        """Whether the permissions allow editing this post in its current state."""
        self.ensure_one()
        channels = self._all_channels()
        if self.state not in DRAFT_STATES + ('pending',):
            return channels._user_has_level('publish')
        return (self._privilege_covers(operation) or channels._user_has_level('draft')
                or channels._user_has_level('publish'))

    def _check_edit_rights(self, operation='write'):
        for post in self:
            if post._user_can_edit(operation):
                continue
            if post.state in DRAFT_STATES or post.state == 'pending':
                post._all_channels()._check_level('draft', 'edit this post')
            else:
                post._all_channels()._check_level('publish', 'edit a scheduled or published post')

    def _check_workflow_edit(self):
        """For the buttons that move a post on as part of editing it (their write is sudo)."""
        self.check_access('write')
        self._check_edit_rights()

    @api.model
    def _check_can_propose(self):
        user = self.env.user
        if not (self.env['social.channel']._is_social_admin() or user.social_page_permission or any(
                user.has_group('social_manager.group_social_post_%s' % permission)
                for permission in ('create_only', 'edit_own', 'edit_team', 'edit_all'))):
            raise AccessError('You need a permission to create posts to ask the AI for proposals.')

    def _set_state(self, state, **vals):
        """Workflow state changes go through here, once the caller has checked the user's
        permission; direct writes of `state` are refused."""
        vals['state'] = state
        return self.sudo().with_context(social_post_workflow=True).write(vals)

    def _check_state_write(self, vals):
        if 'state' in vals and not self.env.su and not self.env.context.get('social_post_workflow'):
            raise AccessError('Use the buttons on the post to change its status.')

    @api.model
    def default_get(self, fields_list):
        """A new post from a Page / Channel belongs to that Page's company."""
        res = super().default_get(fields_list)
        if 'company_ids' in res and res.get('channel_ids') and 'default_company_ids' not in self.env.context:
            companies = self._companies_of_channels(res['channel_ids'])
            if companies:
                res['company_ids'] = [(6, 0, companies.ids)]
        return res

    @api.model
    def _companies_of_channels(self, commands):
        """The companies of the Pages / Channels in these x2many commands (or ids)."""
        ids = []
        for command in commands or []:
            if isinstance(command, int):
                ids.append(command)
            elif command[0] == 4:
                ids.append(command[1])
            elif command[0] == 6:
                ids += command[2]
        return self.env['social.channel'].sudo().browse(ids).exists().company_id.sudo(self.env.su)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'company_ids' not in vals:
                companies = self._companies_of_channels(vals.get('channel_ids'))
                if companies:
                    vals['company_ids'] = [(6, 0, companies.ids)]
        if not self.env.su:
            for vals in vals_list:
                if vals.get('state', 'draft') not in ('draft', 'proposed'):
                    raise AccessError('New posts start as proposals or drafts.')
        posts = super().create(vals_list)
        if not self.env.su:
            posts._check_edit_rights('create')
        return posts

    def write(self, vals):
        self._check_state_write(vals)
        content_change = set(vals) - LIFECYCLE_FIELDS
        if content_change and not self.env.su:
            self._check_edit_rights()
        result = super().write(vals)
        if content_change and 'channel_ids' in vals and not self.env.su:
            self._check_edit_rights()
        return result

    def unlink(self):
        if not self.env.su:
            for post in self:
                channels = post._all_channels()
                if not post._privilege_covers('unlink') and (
                        post.state not in ('proposed', 'dismissed') or channels):
                    channels._check_level('delete', 'delete posts')
        return super().unlink()

    def copy_data(self, default=None):
        vals_list = super().copy_data(default=default)
        for post, vals in zip(self, vals_list):
            vals['name'] = '%s (copy)' % post.name
        return vals_list

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def _check_ready(self):
        for post in self:
            if not post._all_channels():
                raise UserError('Choose at least one Page / Channel for "%s".' % post.name)
            if not (post.message or post.attachment_ids or post.link_url or post._all_linked('product_ids')):
                raise UserError('"%s" has nothing to post - add content, a link, a product or an image / video.'
                                % post.name)
            for channel in post._all_channels():
                channel.sudo()._get_provider().check_post(post, channel.sudo())

    def _approvers(self):
        """Users who can approve this post."""
        self.ensure_one()
        users = self.env['res.users']
        for channel in self._all_channels().sudo():
            groups = channel.group_approve_id | channel.platform_id.group_approve_id
            users |= groups.all_user_ids
        for xmlid in ('social_manager.group_social_post_approve', 'social_manager.group_social_manager'):
            users |= self.env.ref(xmlid).sudo().all_user_ids
        return users.filtered(lambda u: not u.share and u.active)

    def action_submit(self):
        """Send draft posts to the approvers."""
        self._check_ready()
        for post in self:
            if post.state not in DRAFT_STATES:
                raise UserError('Only draft posts can be submitted for approval.')
            # Someone who may only create posts can still submit their own.
            if not post._privilege_covers('create'):
                post._check_workflow_edit()
            post._set_state('pending')
            approvers = post._approvers() - self.env.user
            if approvers:
                post.sudo().message_subscribe(partner_ids=approvers.partner_id.ids)
            post.sudo().message_post(
                body='Submitted for approval by %s.' % self.env.user.name,
                partner_ids=approvers.partner_id.ids,
                subtype_xmlid='mail.mt_comment',
            )
        return True

    def action_approve(self):
        for post in self:
            if post.state != 'pending':
                raise UserError('Only posts awaiting approval can be approved.')
            post._all_channels()._check_level('approve', 'approve posts')
            post.sudo().write({'approved_by_id': self.env.user.id, 'approval_date': fields.Datetime.now()})
            post.sudo().message_post(body='Approved by %s.' % self.env.user.name)
            post.sudo()._schedule_or_publish()
        return True

    def action_reject(self):
        self.ensure_one()
        self._all_channels()._check_level('approve', 'reject posts')
        return {
            'type': 'ir.actions.act_window',
            'name': 'Reject Post',
            'res_model': 'social.post.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_post_id': self.id},
        }

    def _reject(self, reason):
        self.ensure_one()
        if self.state != 'pending':
            raise UserError('Only posts awaiting approval can be rejected.')
        self._all_channels()._check_level('approve', 'reject posts')
        self._set_state('rejected', rejection_reason=reason)
        self.sudo().message_post(body='Rejected by %s: %s' % (self.env.user.name, reason or ''),
                                 partner_ids=self.user_id.partner_id.ids, subtype_xmlid='mail.mt_comment')

    def action_publish_now(self):
        self._check_ready()
        for post in self:
            post._all_channels()._check_level('publish', 'publish posts')
            if post.state not in DRAFT_STATES + ('pending', 'scheduled'):
                raise UserError('"%s" has already been published.' % post.name)
            post.sudo().scheduled_date = False
            post.sudo()._publish()
        return True

    def action_schedule(self):
        self._check_ready()
        for post in self:
            if post.state not in DRAFT_STATES + ('pending',):
                raise UserError('"%s" has already been scheduled or published.' % post.name)
            post._all_channels()._check_level('publish', 'schedule posts')
            if not post.scheduled_date:
                raise UserError('Set the date and time to publish "%s" first.' % post.name)
            if post.scheduled_date <= fields.Datetime.now():
                raise UserError('The scheduled date of "%s" is in the past.' % post.name)
            post._set_state('scheduled')
        return True

    def action_back_to_draft(self):
        for post in self:
            if post.state not in ('pending', 'scheduled', 'rejected', 'failed'):
                raise UserError('Only posts that are not yet published can go back to draft.')
            if post.state == 'scheduled':
                post._all_channels()._check_level('publish', 'unschedule posts')
            else:
                post._check_workflow_edit()
            post._set_state('draft')
        return True

    def _schedule_or_publish(self):
        for post in self:
            if post.scheduled_date and post.scheduled_date > fields.Datetime.now():
                post._set_state('scheduled')
            else:
                post._publish()

    def _publish(self):
        """Create a publication per channel (if missing) and publish them."""
        for post in self:
            post._set_state('posting')
            Publication = self.env['social.post.publication'].sudo()
            for channel in post._all_channels():
                publication = post.publication_ids.filtered(lambda p: p.channel_id == channel)
                if not publication:
                    publication = Publication.create({'post_id': post.id, 'channel_id': channel.id})
                if publication.state != 'posted':
                    publication._publish()
            failed = post.publication_ids.filtered(lambda p: p.state == 'failed')
            if 'posted' in post.publication_ids.mapped('state'):
                post._set_state('posted', published_date=fields.Datetime.now())
            else:
                post._set_state('failed')
            if failed:
                post.message_post(body=Markup('Publishing failed on:<ul>%s</ul>') % Markup().join(
                    Markup('<li>%s: %s</li>') % (p.channel_id.display_name, p.failure_reason or '')
                    for p in failed))

    def action_retry(self):
        self.ensure_one()
        self._all_channels()._check_level('publish', 'publish posts')
        self.sudo()._publish()
        return True

    def action_delete_from_platforms(self):
        """Delete the published posts on the platforms; the post stays in Odoo as a record."""
        for post in self:
            if not post._privilege_covers('unlink'):
                post._all_channels()._check_level('delete', 'delete posts')
            post.sudo().publication_ids.filtered(lambda p: p.state == 'posted')._delete_on_platform()
        return True

    def action_sync(self):
        self.publication_ids.filtered(lambda p: p.state == 'posted' and p.external_id)._sync_from_platform()
        return True

    @api.model
    def _cron_publish_scheduled(self):
        posts = self.search([('state', '=', 'scheduled'), ('scheduled_date', '<=', fields.Datetime.now())])
        for post in posts:
            try:
                with self.env.cr.savepoint():
                    post._publish()
            except Exception as exc:
                _logger.exception('Social Manager: publishing post %s failed', post.id)
                post._set_state('failed')
                post.message_post(body='Publishing failed: %s' % exc)

    # ------------------------------------------------------------------
    # AI proposals
    # ------------------------------------------------------------------
    def action_accept_proposal(self):
        """Progress an AI proposal: it becomes an ordinary draft post."""
        for post in self.filtered(lambda p: p.state in ('proposed', 'dismissed')):
            post._check_workflow_edit()
            post._set_state('draft')
            post.sudo().message_post(body='AI proposal accepted by %s.' % self.env.user.name)
        return True

    def action_dismiss_proposal(self):
        for post in self.filtered(lambda p: p.state == 'proposed'):
            post._check_workflow_edit()
            post._set_state('dismissed')
            post.sudo().message_post(body='AI proposal dismissed by %s.' % self.env.user.name)
        return True

    def action_open_merge_wizard(self):
        """Merge proposals: from the list the selected ones, from a proposal others into it."""
        action = self.env['ir.actions.act_window']._for_xml_id('social_manager.action_social_post_merge_wizard')
        proposals = self.filtered(lambda p: p.state == 'proposed')
        if self.env.context.get('merge_into_this'):
            action['context'] = {'default_target_post_id': proposals[:1].id}
        else:
            action['context'] = {'default_post_ids': [(6, 0, proposals.ids)]}
        return action

    def _merge_proposals(self, others):
        """Merge other proposals into this one, which also gets their Pages / Channels and
        Companies. The others are deleted; what they proposed is kept in this one's chatter."""
        self.ensure_one()
        others -= self
        if not others:
            raise UserError('Choose at least one other proposal to merge into "%s".' % self.name)
        proposals = self | others
        if any(post.state != 'proposed' for post in proposals):
            raise UserError('Only proposed posts can be merged.')
        proposals._check_workflow_edit()
        target, others = self.sudo(), others.sudo()
        channels = others._all_linked('channel_ids')
        note = Markup().join(post._merge_note() for post in others)
        others._merge_move_related(target)
        target.write({
            'company_ids': [(4, company.id) for company in others._all_linked('company_ids') | channels.company_id],
            'channel_ids': [(4, channel.id) for channel in channels],
            'product_ids': [(4, product.id) for product in others._all_linked('product_ids')],
        })
        target.message_post(body=Markup('%s merged these proposals into this one:%s') % (self.env.user.name, note))
        others.unlink()

    def _merge_note(self):
        """What this proposal said, for the chatter of the one it is merged into."""
        self.ensure_one()
        lines = [
            ('Companies', ', '.join(self._all_linked('company_ids').mapped('name'))),
            ('Pages / Channels', ', '.join(self._all_linked('channel_ids').mapped('display_name'))),
            ('Special Event / Release', self.event_id.name),
            ('Suggested Posting Date', self.ai_suggested_date and self.ai_suggested_date.strftime('%d/%m/%Y')),
            ('Link to Share', self.link_url),
            ('Featured Products', ', '.join(self._all_linked('product_ids').mapped('name'))),
            ('Post Content', self.message),
            ('Why the AI Suggests This', self.ai_rationale),
            ('Action Items', self.ai_action_items),
        ]
        return Markup('<p><b>%s</b></p><ul>%s</ul>') % (self.name, Markup().join(
            Markup('<li>%s: %s</li>') % (label, Markup('<br/>').join(value.splitlines()))
            for label, value in lines if value))

    def _merge_move_related(self, target):
        """Move what is linked to these posts to `target` before they are deleted."""
        self.env['ir.attachment'].sudo().search([
            ('res_model', '=', self._name), ('res_id', 'in', self.ids),
        ]).write({'res_id': target.id})
        self.with_context(active_test=False).activity_ids.write({'res_id': target.id})

    def action_ai_recommend(self):
        """Ask the AI for proposed posts now (the weekly scheduled action does the same)."""
        self._check_can_propose()
        ai_check(self.env, PARAM_AI_RECOMMENDATIONS, 'AI Recommendations')
        companies = self._ai_proposal_companies()
        if not companies:
            raise UserError('No company has a connected Page / Channel to propose posts for. Connect an '
                            'account from Configuration > Platforms first.')
        # One request per company, so each company's proposals are saved as soon as they are ready.
        return ai_job_action(self.env['social.post'], 'ai_job_recommend', 'Proposing posts by AI',
                             batches=[[company.id] for company in companies])

    def action_ai_rank(self):
        """Rank recently published posts by performance."""
        ai_check(self.env, PARAM_AI_ANALYSIS, 'AI Analysis')
        return ai_job_action(self.env['social.post'], 'ai_job_rank', 'Ranking post performance by AI')

    def get_ai_job_steps(self, method):
        """Steps for the AI progress overlay, worded for what the AI is about to do."""
        ai = ai_provider_label(self.env)
        if method == 'ai_job_recommend':
            # One AI step per company, in the order of the action's batches.
            steps = ['Gathering the Pages / Channels, upcoming events and best performing posts of each company']
            for company in self._ai_proposal_companies():
                channels = self._ai_proposal_channels(company)
                events = self._ai_proposal_events(company)
                steps.append('Asking %s to propose posts for %s (%s) about %s' % (
                    ai, company.name, ', '.join(channels.mapped('name')[:5]),
                    ', '.join(events.mapped('name')[:5]) or 'upcoming special days'))
            return steps + ['Adding the proposals to Social Manager']
        if method == 'ai_job_rank':
            count = len(self._posts_to_rank())
            return [
                'Collecting the metrics of %s' % plural(count, 'published post'),
                'Asking %s to rank %s and explain what works' % (ai, plural(count, 'post')),
                'Updating the posts\' performance ranks',
            ]
        return ['Asking %s' % ai, 'Updating the records']

    @api.model
    def _posts_to_rank(self):
        return self.search([('state', '=', 'posted')], order='published_date desc', limit=50)

    @api.model
    def _best_performing_posts(self, channels, limit=10):
        """Best posts on these Pages / Channels by AI rank (when ranked) and engagement, for the AI
        to build on."""
        posts = self.search([('state', '=', 'posted'), ('channel_ids', 'in', channels.ids)],
                            order='engagement_score desc', limit=100)
        ranked = posts.filtered('ai_performance_rank').sorted('ai_performance_rank')
        return (ranked | posts)[:limit]

    def _ai_post_summary(self):
        self.ensure_one()
        return {
            'id': self.id,
            'title': self.name,
            'content': (self.message or '')[:1500],
            'platforms': ', '.join(self.channel_ids.mapped(lambda c: '%s (%s)' % (c.name, c.platform_id.name))),
            'published': (fields.Datetime.context_timestamp(self, self.published_date).strftime('%d/%m/%Y %H:%M')
                          if self.published_date else ''),
            'has_media': bool(self.attachment_ids),
            'likes': self.likes_count,
            'reactions': self.reactions_count,
            'comments': self.comments_count,
            'shares': self.shares_count,
            'views': self.views_count,
            'engagement_score': round(self.engagement_score, 2),
            'income': self.income_total,
            'ai_rank': self.ai_performance_rank or None,
            'ai_insight': self.ai_performance_note or '',
        }

    def ai_job_rank(self):
        import json
        ai_check(self.env, PARAM_AI_ANALYSIS, 'AI Analysis')
        posts = self._posts_to_rank()
        if not posts:
            return {'type': 'warning', 'message': 'There are no published posts to rank yet.'}
        data = ai_request_json(self.env, (
            'You are a social media performance analyst for %s. Rank these published posts from '
            'best (1) to worst performing, weighing engagement relative to reach, comments, shares, '
            'views and income. For each post give one short sentence explaining what made it work '
            'or not (style, topic, format, timing).\n\n'
            'Posts (JSON):\n%s\n\n'
            'Respond with ONLY JSON: {"ranking": [{"id": <post id>, "rank": <1..n>, '
            '"insight": "..."}], "what_works": "2-3 sentences on the post styles that perform best"}'
        ) % (self.env.company.name, json.dumps([p._ai_post_summary() for p in posts], default=str)))
        ranking = data.get('ranking') if isinstance(data, dict) else data
        now = fields.Datetime.now()
        posts.sudo().write({'ai_performance_rank': 0})
        updated = 0
        for item in ranking or []:
            post = posts.filtered(lambda p: p.id == item.get('id'))
            if post and isinstance(item.get('rank'), int):
                post.sudo().write({
                    'ai_performance_rank': item['rank'],
                    'ai_performance_note': item.get('insight') or '',
                    'ai_ranked_date': now,
                })
                updated += 1
        if isinstance(data, dict) and data.get('what_works'):
            self.env['ir.config_parameter'].sudo().set_param('social_manager.ai_what_works', data['what_works'])
        return {'type': 'success', 'message': 'Ranked %s by performance.' % plural(updated, 'post')}

    @api.model
    def _ai_all_companies(self):
        """self with all of the user's companies switched on, whatever the company switcher says."""
        companies = self.env.company | self.env.user.company_ids
        return self.with_context(allowed_company_ids=companies.ids)

    @api.model
    def _ai_proposal_channels(self, company=None):
        """The connected Pages / Channels the AI can propose posts for."""
        domain = [('connection_state', '=', 'connected')]
        if company:
            domain.append(('company_id', '=', company.id))
        return self._ai_all_companies().env['social.channel'].search(domain)

    @api.model
    def _ai_proposal_companies(self):
        """The user's companies with a connected Page / Channel (every company's for the weekly
        scheduled action, which runs as superuser)."""
        return self._ai_proposal_channels().company_id.sorted(lambda c: (c.sequence, c.name, c.id))

    @api.model
    def _ai_proposal_events(self, company):
        """Upcoming events of the company, or that prefer one of its Pages / Channels."""
        Event = self._ai_all_companies().env['social.event']
        return Event.search([
            '|', ('company_id', '=', company.id),
            ('channel_ids', 'in', self._ai_proposal_channels(company).ids),
        ] + Event._upcoming_domain())

    def ai_job_recommend(self, company_id=None):
        """Propose posts for one company, or for each company with Pages / Channels."""
        self._check_can_propose()
        ai_check(self.env, PARAM_AI_RECOMMENDATIONS, 'AI Recommendations')
        companies = self._ai_proposal_companies()
        if company_id:
            companies = companies.filtered(lambda c: c.id == company_id)
        if not companies:
            return {'type': 'warning', 'message': 'There is no connected Page / Channel to propose posts for.'}
        counts = []
        for company in companies:
            try:
                counts.append((company, self._ai_generate_proposals(company)))
            except UserError as exc:
                raise UserError('Could not propose posts for %s: %s' % (company.name, exc)) from exc
        proposed = [(company, count) for company, count in counts if count]
        if not proposed:
            return {'type': 'warning', 'message': 'The AI did not propose any posts for %s this time.'
                                                  % ', '.join(companies.mapped('name'))}
        message = 'The AI proposed %s - see Posts > Proposed.' % ', '.join(
            '%s for %s' % (plural(count, 'post'), company.name) for company, count in proposed)
        hidden = [company.name for company, _count in proposed if company not in self.env.companies]
        if hidden:
            message += ' Switch on %s in the company switcher to see them.' % ', '.join(hidden)
        return {'type': 'success', 'message': message}

    @api.model
    def _cron_ai_recommendations(self):
        if not ai_recommendations_enabled(self.env):
            return
        for company in self._ai_proposal_companies():
            try:
                self._ai_generate_proposals(company)
            except UserError as exc:  # keep going with the other companies
                _logger.warning('Social Manager: AI recommendations for %s failed: %s', company.name, exc)

    @api.model
    def _ai_generate_proposals(self, company):
        """Send the current date and the company's upcoming events/releases, channels and best posts
        to the AI and create a Proposed post of that company for each suggestion. A proposal can go to
        several of the company's channels, never to another company's."""
        import json
        self = self._ai_all_companies().with_company(company)
        today = fields.Date.context_today(self)
        channels = self._ai_proposal_channels(company)
        events = self._ai_proposal_events(company)
        best = self._best_performing_posts(channels)
        what_works = self.env['ir.config_parameter'].sudo().get_param('social_manager.ai_what_works') or ''
        recent_titles = self.search([
            ('create_date', '>=', fields.Date.subtract(today, days=60)),
            '|', ('company_ids', 'in', company.ids), ('channel_ids', 'in', channels.ids),
        ]).mapped('name')
        context = {
            'today': today.strftime('%d/%m/%Y (%A)'),
            'company': company.name,
            'country': company.country_id.name or '',
            'channels': [{'id': c.id, 'name': c.name, 'platform': c.platform_id.name,
                          'followers': c.follower_count} for c in channels],
            'upcoming_events_and_releases': [e._ai_summary(channels) for e in events],
            'best_performing_posts': [p._ai_post_summary() for p in best],
            'what_works': what_works,
            'recent_post_titles_to_avoid_repeating': recent_titles[:50],
        }
        data = ai_request_json(self.env, (
            'You are the social media manager for %s. Using the information below, propose social '
            'media posts for the coming weeks: one for each upcoming company event or release that '
            'needs one, plus posts for relevant special days, holidays or awareness days in %s. '
            'Write only for this company, never on behalf of another one. All the channels listed belong '
            'to it, so when a post suits several of them propose it once with all of their ids rather '
            'than once per channel. '
            'Build on the style, format and topics of the best performing posts. For each proposal '
            'write ready-to-post draft copy suited to the chosen channels, and the action items '
            'needed to make it happen (e.g. photos to take, approvals, links to prepare).\n\n'
            'Information (JSON):\n%s\n\n'
            'Respond with ONLY JSON: {"proposals": [{"title": "...", "content": "draft post copy", '
            '"channel_ids": [ids from channels], "event_id": <id from upcoming_events_and_releases or null>, '
            '"suggested_date": "dd/mm/yyyy", "rationale": "why, and which past post style it builds on", '
            '"action_items": ["...", "..."]}]}'
        ) % (company.name, context['country'] or 'our country', json.dumps(context, default=str)))
        proposals = data.get('proposals') if isinstance(data, dict) else data
        Post = self.sudo()
        created = 0
        for item in proposals or []:
            if not isinstance(item, dict) or not item.get('title'):
                continue
            channel_ids = [cid for cid in (item.get('channel_ids') or []) if cid in channels.ids]
            event = events.filtered(lambda e: e.id == item.get('event_id'))
            suggested = False
            if item.get('suggested_date'):
                try:
                    from datetime import datetime
                    suggested = datetime.strptime(item['suggested_date'], '%d/%m/%Y').date()
                except (TypeError, ValueError):
                    suggested = False
            action_items = item.get('action_items') or []
            if isinstance(action_items, list):
                action_items = '\n'.join('- %s' % a for a in action_items)
            Post.create({
                'name': item['title'][:200],
                'message': item.get('content') or '',
                'channel_ids': [(6, 0, channel_ids)],
                'event_id': event[:1].id,
                'state': 'proposed',
                'is_ai_proposal': True,
                'ai_rationale': item.get('rationale') or '',
                'ai_action_items': action_items,
                'ai_suggested_date': suggested,
                'ai_proposed_date': fields.Datetime.now(),
                'user_id': False,
                'company_ids': [(6, 0, company.ids)],
            })
            created += 1
        return created

    # ------------------------------------------------------------------
    # Smart buttons
    # ------------------------------------------------------------------
    def action_view_comments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('social_manager.action_social_comment')
        action['domain'] = [('post_id', '=', self.id)]
        return action

    def action_view_income(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('social_manager.action_social_income')
        action['domain'] = [('post_id', '=', self.id)]
        return action

    def action_ai_analyse_comments(self):
        self.ensure_one()
        ai_check(self.env, PARAM_AI_ANALYSIS, 'AI Analysis')
        comments = self.comment_ids
        if not comments:
            raise UserError('This post has no comments to analyse yet - synchronise it first.')
        return ai_job_action(comments, 'ai_job_analyse', 'Analysing comments by AI')


class SocialPostRejectWizard(models.TransientModel):
    _name = 'social.post.reject.wizard'
    _description = 'Reject Social Post'

    post_id = fields.Many2one('social.post', required=True)
    reason = fields.Text(required=True)

    def action_reject(self):
        self.post_id._reject(self.reason)
        return {'type': 'ir.actions.act_window_close'}
