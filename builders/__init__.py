from . import filesystem_source, rest_api

BUILDERS = {"rest_api": rest_api.build, "filesystem_source": filesystem_source.build}
