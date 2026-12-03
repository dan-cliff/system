# -*- coding: utf-8 -*-
import base64
import logging

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import plaintext2html

from odoo.addons.hazard_management.models.hazard_report import PRIORITIES

from . import hazard_ai

_logger = logging.getLogger(__name__)

# Workflow state: buttons depend on it (CLAUDE.md > Choice fields).
ANALYSIS_STATES = [('draft', 'Draft'), ('analysed', 'Analysed'), ('done', 'Hazards Raised')]
# The AI answers with words; actions take Odoo's priority values.
AI_PRIORITIES = {'normal': '0', 'important': '1', 'very_important': '2', 'critical': '3'}
# Any of these Hazards permissions lets a user raise hazards.
HAZARD_CREATE_GROUPS = (
    'hazard_management.group_hazard_create_only', 'hazard_management.group_hazard_edit_own',
    'hazard_management.group_hazard_edit_team', 'hazard_management.group_hazard_edit_all',
)

SYSTEM_PROMPT = """You are an experienced workplace health and safety inspector. You look at photos of a \
workplace and identify the safety hazards that are actually visible in them, the way a careful inspector \
would on a walk-through. You are practical and specific: you name the exact thing that is wrong and where \
it is in the photo, and you recommend corrective actions following the Hierarchy of Controls (eliminate \
or substitute the hazard where you can, before relying on engineering, administrative controls or PPE). \
You never invent hazards you cannot see, and you do not report the same hazard twice."""


class HazardPhotoAnalysis(models.Model):
    """Photos of a workplace that the AI looks over for safety hazards, raising
    hazard reports with recommended corrective actions for what it finds."""
    _name = 'hazard.photo.analysis'
    _description = 'Hazard Photo Analysis'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_taken desc, id desc'
    _rec_names_search = ['name', 'reference']

    reference = fields.Char(readonly=True, copy=False, index=True, default='/')
    name = fields.Char(string='Title', required=True, tracking=True)
    active = fields.Boolean(default=True)
    state = fields.Selection(
        ANALYSIS_STATES, string='Status', default='draft', required=True, tracking=True, copy=False, index=True)
    location_description = fields.Char(
        string='Where', tracking=True, help='Where the photos were taken, e.g. "Workshop" or "Loading dock".')
    context_notes = fields.Text(
        string='Notes for the AI',
        help='Anything that helps the AI judge the photos: what the area is used for, who works there, '
             'what to look out for.')
    date_taken = fields.Datetime(string='Taken At', required=True, default=fields.Datetime.now, tracking=True)
    user_id = fields.Many2one(
        'res.users', string='Responsible', default=lambda self: self.env.user, tracking=True, index=True,
        domain=[('share', '=', False)])
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, index=True, tracking=True,
        default=lambda self: self.env.company)

    photo_ids = fields.One2many('hazard.photo.analysis.photo', 'analysis_id', string='Photos')
    photo_count = fields.Integer(compute='_compute_counts')
    image_128 = fields.Image(compute='_compute_image', string='Photo')
    finding_ids = fields.One2many('hazard.photo.analysis.finding', 'analysis_id', string='Hazards Found')
    finding_count = fields.Integer(compute='_compute_counts', string='Findings')
    summary = fields.Text(string='AI Summary', readonly=True, copy=False)
    ai_provider = fields.Char(string='Analysed By', readonly=True, copy=False)
    date_analysed = fields.Datetime(string='Analysed At', readonly=True, copy=False)
    hazard_ids = fields.One2many('hazard.report', 'analysis_id', string='Hazard Reports')
    hazard_count = fields.Integer(compute='_compute_counts', string='Reports Raised')
    ai_available = fields.Boolean(compute='_compute_ai_available')

    @api.depends('photo_ids', 'finding_ids', 'hazard_ids')
    def _compute_counts(self):
        for analysis in self:
            analysis.photo_count = len(analysis.photo_ids)
            analysis.finding_count = len(analysis.finding_ids)
            analysis.hazard_count = len(analysis.hazard_ids)

    @api.depends('photo_ids.image_128')
    def _compute_image(self):
        for analysis in self:
            analysis.image_128 = analysis.photo_ids[:1].image_128

    def _compute_ai_available(self):
        available = hazard_ai.ai_available(self.env)
        for analysis in self:
            analysis.ai_available = available

    @api.depends('reference', 'name')
    def _compute_display_name(self):
        for analysis in self:
            if analysis.reference and analysis.reference != '/':
                analysis.display_name = f'{analysis.reference} {analysis.name or ""}'.strip()
            else:
                analysis.display_name = analysis.name

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('reference', '/') == '/':
                vals['reference'] = self.env['ir.sequence'].next_by_code('hazard.photo.analysis') or '/'
        return super().create(vals_list)

    # ── Photos ───────────────────────────────────────────────────────────
    def action_upload_photos(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._('Upload Photos'),
            'res_model': 'hazard.photo.analysis.upload',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_analysis_id': self.id},
        }

    # ── AI analysis (started from the hazard_ai_analyse widget) ──────────
    def _check_can_analyse(self):
        self.ensure_one()
        if not hazard_ai.ai_available(self.env):
            raise UserError(hazard_ai.no_ai_message(self.env))
        self.check_access('write')
        if self.state == 'done':
            raise UserError(self.env._('Hazard reports have already been raised from this analysis.'))
        if not self.photo_ids:
            raise UserError(self.env._('Add one or more photos to analyse first.'))
        if len(self.photo_ids) > hazard_ai.MAX_PHOTOS:
            raise UserError(self.env._(
                'The AI can look at %s photos at a time. Split the photos over several analyses.',
                hazard_ai.MAX_PHOTOS))

    def get_ai_analysis_description(self):
        """What the progress overlay says the AI is doing."""
        self._check_can_analyse()
        return {
            'provider': hazard_ai.provider_label(self.env),
            'photo_count': len(self.photo_ids),
            'location': self.location_description or '',
        }

    def _ai_options(self):
        """{label: record} of the option lists the AI chooses from."""
        def names(model):
            return {rec.name: rec for rec in self.env[model].search([])}
        return {
            'categories': names('hazard.category'),
            'likelihoods': names('hazard.likelihood'),
            'consequences': names('hazard.consequence'),
            'control_types': names('hazard.control.type'),
        }

    def _ai_schema(self, options):
        def enum(values):
            return {'type': 'string', 'enum': list(values) or ['']}
        action = hazard_ai.json_object(
            title={'type': 'string'},
            description={'type': 'string'},
            control_type=enum(options['control_types']),
            priority=enum(AI_PRIORITIES),
            due_in_days={'type': 'integer'},
        )
        hazard = hazard_ai.json_object(
            title={'type': 'string'},
            description={'type': 'string'},
            category=enum(options['categories']),
            where_in_photos={'type': 'string'},
            photo_numbers={'type': 'array', 'items': {'type': 'integer'}},
            likelihood=enum(options['likelihoods']),
            consequence=enum(options['consequences']),
            immediate_action={'type': 'string'},
            actions={'type': 'array', 'items': action},
        )
        return hazard_ai.json_object(summary={'type': 'string'}, hazards={'type': 'array', 'items': hazard})

    def _ai_prompt(self, options):
        self.ensure_one()

        def describe(records):
            return '\n'.join(
                f'- {name}' + (f': {rec.description}' if rec.description else '')
                + (f' (score {rec.score})' if 'score' in rec._fields else '')
                for name, rec in records.items())

        context = [
            f'Where the photos were taken: {self.location_description}' if self.location_description else '',
            f'About the workplace: {self.company_id.hazard_ai_context}' if self.company_id.hazard_ai_context else '',
            f'Notes from the person who took the photos: {self.context_notes}' if self.context_notes else '',
        ]
        return f"""Look over the {len(self.photo_ids)} photo(s) above for workplace safety hazards.

{chr(10).join(c for c in context if c)}

For each distinct hazard you can see, give:
- title: a short, specific title (e.g. "Frayed power lead across walkway"), no reference numbers
- description: what the hazard is, what you can see in the photo, and how someone could be hurt
- category: one of the categories below
- where_in_photos: where it is in the photo(s), so someone on site can find it
- photo_numbers: the numbers of the photos that show it
- likelihood and consequence: your rating, from the lists below, of the risk as it stands now
- immediate_action: what should be done straight away to make it safe (empty if nothing is urgent)
- actions: one to three corrective actions to control it, most effective control first, each with a
  title (an instruction, e.g. "Replace the damaged lead"), a description of what to do, the control
  type from the list below, a priority (normal, important, very_important or critical) and how many
  days from now it should be done by (0 for today)

Categories:
{describe(options['categories'])}

Likelihood:
{describe(options['likelihoods'])}

Consequence:
{describe(options['consequences'])}

Control types (Hierarchy of Controls, most effective first):
{describe(options['control_types'])}

Also give a one or two sentence summary of the overall condition of the area. If you see no hazards,
return an empty list of hazards and say so in the summary."""

    def action_ai_analyse(self):
        """Have the AI look over the photos and list the hazards it finds,
        with recommended actions. Replaces earlier findings that have not
        become hazard reports yet."""
        self._check_can_analyse()
        images = []
        for number, photo in enumerate(self.photo_ids.with_context(bin_size=False), start=1):
            prepared = hazard_ai.prepare_image(base64.b64decode(photo.image_1920))
            if not prepared:
                raise UserError(self.env._('Photo %(number)s ("%(name)s") could not be read. Remove it or '
                                           'upload it again.', number=number, name=photo.name or ''))
            caption = f' ({photo.name})' if photo.name else ''
            images.append((f'Photo {number}{caption}:', *prepared))
        options = self._ai_options()
        answer = hazard_ai.ai_read_images(
            self.env, self._ai_prompt(options), images, system=SYSTEM_PROMPT, schema=self._ai_schema(options))
        self._ai_apply(answer, options)
        return True

    def _ai_apply(self, answer, options):
        self.ensure_one()

        def pick(records, name):
            """Id of the option the AI named (matched without regard to case), or False."""
            name = (name or '').strip().lower()
            return next((rec.id for label, rec in records.items() if label.lower() == name), False)

        photos = self.photo_ids.sorted(lambda p: (p.sequence, p.id))
        self.finding_ids.filtered(lambda f: not f.hazard_id).unlink()
        vals_list = []
        for sequence, hazard in enumerate(answer.get('hazards') or [], start=1):
            if not isinstance(hazard, dict) or not (hazard.get('title') or '').strip():
                continue
            numbers = [n for n in hazard.get('photo_numbers') or [] if isinstance(n, int) and 0 < n <= len(photos)]
            recommendations = []
            for rec_seq, action in enumerate(hazard.get('actions') or [], start=1):
                if not isinstance(action, dict) or not (action.get('title') or '').strip():
                    continue
                days = action.get('due_in_days')
                recommendations.append((0, 0, {
                    'sequence': rec_seq,
                    'name': action['title'].strip()[:250],
                    'description': action.get('description') or '',
                    'control_type_id': pick(options['control_types'], action.get('control_type')),
                    'priority': AI_PRIORITIES.get(action.get('priority'), '0'),
                    'due_days': max(days, 0) if isinstance(days, int) else 7,
                }))
            vals_list.append({
                'analysis_id': self.id,
                'sequence': sequence,
                'name': hazard['title'].strip()[:250],
                'description': hazard.get('description') or '',
                'category_id': pick(options['categories'], hazard.get('category')),
                'likelihood_id': pick(options['likelihoods'], hazard.get('likelihood')),
                'consequence_id': pick(options['consequences'], hazard.get('consequence')),
                'location_hint': hazard.get('where_in_photos') or '',
                'immediate_action': hazard.get('immediate_action') or '',
                'photo_ids': [(6, 0, [photos[n - 1].id for n in numbers])],
                'recommendation_ids': recommendations,
            })
        findings = self.env['hazard.photo.analysis.finding'].create(vals_list)
        provider = hazard_ai.provider_label(self.env)
        self.write({
            'state': 'analysed',
            'summary': answer.get('summary') or '',
            'ai_provider': provider,
            'date_analysed': fields.Datetime.now(),
        })
        self.message_post(body=self.env._(
            '%(provider)s analysed %(photos)s photo(s) and found %(count)s hazard(s).',
            provider=provider, photos=len(photos), count=len(findings)))
        return findings

    # ── Raising hazard reports ───────────────────────────────────────────
    def _check_can_raise_hazards(self):
        if not any(self.env.user.has_group(group) for group in HAZARD_CREATE_GROUPS):
            raise AccessError(self.env._(
                'Raising hazard reports needs a Hazards permission that lets you create hazards '
                '(e.g. "Hazards: Create and Edit Own"). Ask your administrator.'))

    def action_create_hazards(self):
        """Raise a hazard report, with its photos and recommended actions, for
        every finding marked Include that hasn't become one yet."""
        self.ensure_one()
        self.check_access('write')
        self._check_can_raise_hazards()
        findings = self.finding_ids.filtered(lambda f: f.include and not f.hazard_id)
        if not findings:
            raise UserError(self.env._('Tick Include on the hazards to raise reports for.'))
        hazards = self.env['hazard.report']
        for finding in findings:
            hazard = finding._create_hazard()
            finding.hazard_id = hazard
            hazards |= hazard
        self.state = 'done'
        self.message_post(body=self.env._('%s hazard report(s) raised.', len(hazards)))
        return self.action_view_hazards()

    def action_reset_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_view_hazards(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('hazard_management.action_hazard_report')
        action.update({
            'domain': [('analysis_id', '=', self.id)],
            'context': {'default_analysis_id': self.id},
        })
        if len(self.hazard_ids) == 1:
            action.update({'view_mode': 'form', 'views': [(False, 'form')], 'res_id': self.hazard_ids.id})
        return action


class HazardPhotoAnalysisPhoto(models.Model):
    _name = 'hazard.photo.analysis.photo'
    _description = 'Hazard Photo Analysis Photo'
    _inherit = ['image.mixin']
    _order = 'analysis_id, sequence, id'

    analysis_id = fields.Many2one(
        'hazard.photo.analysis', string='Photo Analysis', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='analysis_id.company_id', store=True)
    name = fields.Char(string='Caption')
    sequence = fields.Integer(default=10)
    image_1920 = fields.Image(required=True)
    number = fields.Integer(compute='_compute_number', string='Photo No.')

    @api.depends('analysis_id.photo_ids', 'sequence')
    def _compute_number(self):
        for photo in self:
            ordered = photo.analysis_id.photo_ids.sorted(lambda p: (p.sequence, p.id))
            photo.number = (ordered.ids.index(photo.id) + 1) if photo.id in ordered.ids else 0

    @api.depends('name', 'number')
    def _compute_display_name(self):
        for photo in self:
            label = self.env._('Photo %s', photo.number) if photo.number else self.env._('Photo')
            photo.display_name = f'{label}: {photo.name}' if photo.name else label


class HazardPhotoAnalysisFinding(models.Model):
    """A hazard the AI found in the photos, before it becomes a hazard report."""
    _name = 'hazard.photo.analysis.finding'
    _description = 'Hazard Photo Analysis Finding'
    _order = 'analysis_id, sequence, id'

    analysis_id = fields.Many2one(
        'hazard.photo.analysis', string='Photo Analysis', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='analysis_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    include = fields.Boolean(default=True, help='Raise a hazard report for this hazard.')
    name = fields.Char(string='Hazard', required=True)
    description = fields.Text()
    category_id = fields.Many2one('hazard.category', string='Category', ondelete='set null')
    likelihood_id = fields.Many2one('hazard.likelihood', string='Likelihood', ondelete='set null')
    consequence_id = fields.Many2one('hazard.consequence', string='Consequence', ondelete='set null')
    risk_score = fields.Integer(compute='_compute_risk', store=True)
    risk_level_id = fields.Many2one('hazard.risk.level', compute='_compute_risk', store=True, string='Risk Level')
    risk_color = fields.Integer(related='risk_level_id.color')
    location_hint = fields.Char(string='Where in the Photos')
    immediate_action = fields.Text(string='Immediate Action')
    photo_ids = fields.Many2many(
        'hazard.photo.analysis.photo', 'hazard_analysis_finding_photo_rel', 'finding_id', 'photo_id',
        string='Shown In', domain="[('analysis_id', '=', analysis_id)]")
    recommendation_ids = fields.One2many(
        'hazard.photo.analysis.recommendation', 'finding_id', string='Recommended Actions')
    recommendation_count = fields.Integer(compute='_compute_recommendation_count', string='Actions')
    hazard_id = fields.Many2one('hazard.report', string='Hazard Report', ondelete='set null', readonly=True)

    @api.depends('likelihood_id.score', 'consequence_id.score')
    def _compute_risk(self):
        Level = self.env['hazard.risk.level']
        for finding in self:
            score = (finding.likelihood_id.score or 0) * (finding.consequence_id.score or 0)
            finding.risk_score = score
            finding.risk_level_id = Level._for_score(score)

    @api.depends('recommendation_ids')
    def _compute_recommendation_count(self):
        for finding in self:
            finding.recommendation_count = len(finding.recommendation_ids)

    def _hazard_values(self):
        self.ensure_one()
        analysis = self.analysis_id
        where = ' – '.join(part for part in (analysis.location_description, self.location_hint) if part)
        return {
            'name': self.name,
            'description': plaintext2html(self.description or ''),
            'category_id': self.category_id.id,
            'likelihood_id': self.likelihood_id.id,
            'consequence_id': self.consequence_id.id,
            'location_description': where[:250],
            'immediate_action': self.immediate_action or False,
            'date_identified': analysis.date_taken,
            'priority': max(self.recommendation_ids.mapped('priority') or ['0']),
            'company_id': analysis.company_id.id,
            'analysis_id': analysis.id,
            'photo_ids': [(0, 0, {
                'name': photo.name or photo.display_name,
                'image_1920': photo.image_1920,
                'sequence': photo.sequence,
                'date_taken': analysis.date_taken,
            }) for photo in (self.photo_ids or analysis.photo_ids).with_context(bin_size=False)],
        }

    def _create_hazard(self):
        """Raise the hazard report and its recommended actions."""
        self.ensure_one()
        hazard = self.env['hazard.report'].create(self._hazard_values())
        hazard._create_hazard_actions([{
            'name': rec.name,
            'description': rec.description,
            'control_type_id': rec.control_type_id.id,
            'priority': rec.priority,
            'days': rec.due_days,
        } for rec in self.recommendation_ids])
        # Users who may only create hazards can't move them on: they stay Reported.
        if hazard.has_access('write'):
            if hazard.risk_level_id:
                hazard.action_assess()
            if hazard.action_ids:
                hazard.action_start_controls()
        hazard.sudo().message_post(body=self.env._(
            'Raised from photo analysis %(analysis)s by %(provider)s. Check the hazard and its actions.',
            analysis=self.analysis_id.display_name, provider=self.analysis_id.ai_provider or 'AI'))
        return hazard


class HazardPhotoAnalysisRecommendation(models.Model):
    """A corrective action the AI recommends for a finding."""
    _name = 'hazard.photo.analysis.recommendation'
    _description = 'Hazard Photo Analysis Recommended Action'
    _order = 'finding_id, sequence, id'

    finding_id = fields.Many2one(
        'hazard.photo.analysis.finding', string='Hazard', required=True, ondelete='cascade', index=True)
    analysis_id = fields.Many2one(related='finding_id.analysis_id', store=True)
    company_id = fields.Many2one(related='finding_id.analysis_id.company_id', store=True)
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Action', required=True)
    description = fields.Text()
    control_type_id = fields.Many2one('hazard.control.type', string='Control Type', ondelete='set null')
    priority = fields.Selection(PRIORITIES, default='0')
    due_days = fields.Integer(string='Due In (Days)', default=7)


class HazardPhotoAnalysisUpload(models.TransientModel):
    """Upload several photos to an analysis at once."""
    _name = 'hazard.photo.analysis.upload'
    _description = 'Upload Photos to Analyse'

    analysis_id = fields.Many2one('hazard.photo.analysis', required=True, ondelete='cascade')
    attachment_ids = fields.Many2many(
        'ir.attachment', 'hazard_analysis_upload_attachment_rel', 'wizard_id', 'attachment_id', string='Photos')

    def action_upload(self):
        self.ensure_one()
        images = self.attachment_ids.filtered(lambda a: (a.mimetype or '').startswith('image/'))
        if not images:
            raise UserError(self.env._('Choose one or more image files to upload.'))
        sequence = max(self.analysis_id.photo_ids.mapped('sequence') or [0])
        vals_list = []
        for attachment in images:
            sequence += 1
            vals_list.append({
                'analysis_id': self.analysis_id.id,
                'name': (attachment.name or '').rsplit('.', 1)[0],
                'image_1920': attachment.datas,
                'sequence': sequence,
            })
        self.env['hazard.photo.analysis.photo'].create(vals_list)
        self.attachment_ids.sudo().unlink()
        return {'type': 'ir.actions.act_window_close'}
