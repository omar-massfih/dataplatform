from dlt.sources.rest_api import rest_api_resources

from . import filesystem_source

BUILDERS = {
    "rest_api": rest_api_resources,
    "filesystem_source": filesystem_source.build,
}
