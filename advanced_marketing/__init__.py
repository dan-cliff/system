from . import controllers
from . import models
from . import wizard


def post_init_hook(env):
    env['advanced.marketing.legacy.import']._replace_old_apps()
