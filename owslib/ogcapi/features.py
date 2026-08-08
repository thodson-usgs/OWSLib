# =============================================================================
# Copyright (c) 2022 Tom Kralidis
#
# Author: Tom Kralidis <tomkralidis@gmail.com>
#
# Contact email: tomkralidis@gmail.com
# =============================================================================

from copy import deepcopy
import logging
from urllib.parse import urlencode

from owslib.ogcapi import Collections
from owslib.util import Authentication

LOGGER = logging.getLogger(__name__)


class Features(Collections):
    """Abstraction for OGC API - Features"""

    def __init__(self, url: str, json_: str = None, timeout: int = 30,
                 headers: dict = None, auth: Authentication = None):
        __doc__ = Collections.__doc__  # noqa
        super().__init__(url, json_, timeout, headers, auth)

    def feature_collections(self) -> list:
        """
        implements /collections filtered on features

        @returns: `list` of filtered collections object
        """

        features_ = []
        collections_ = super().collections()

        for c_ in collections_['collections']:
            if 'itemType' in c_ and c_['itemType'].lower() == 'feature':
                features_.append(c_['id'])

        return features_

    def collection_queryables(self, collection_id: str) -> dict:
        """
        implements /collections/{collectionId}/queryables

        @type collection_id: string
        @param collection_id: id of collection

        @returns: `dict` of feature collection queryables
        """

        path = f'collections/{collection_id}/queryables'
        return self._request(path=path)

    def collection_create(self, data: str) -> bool:
        """
        implements POST /collections

        @type collection_id: string
        @type data: string
        @param data: collection data

        @returns: single collection result
        """

        path = 'collections'

        self.headers['Content-Type'] = 'application/json'

        _ = self._request(method='POST', path=path, data=data)

        return True

    def collection_update(self, collection_id: str, data: str) -> bool:
        """
        implements PUT /collections/{collectionId}

        @type collection_id: string
        @param collection_id: id of collection
        @type data: string
        @param data: collection data

        @returns: ``bool`` of update result
        """

        path = f'collections/{collection_id}'
        _ = self._request(method='PUT', path=path, data=data)

        return True

    def collection_delete(self, collection_id: str) -> bool:
        """
        implements DELETE /collections/{collectionId}

        @type collection_id: string
        @param collection_id: id of collection

        @returns: ``bool`` of deletion result
        """

        path = f'collections/{collection_id}'
        _ = self._request(method='DELETE', path=path)

        return True

    def collection_items(self, collection_id: str, **kwargs: dict) -> dict:
        """
        implements /collection/{collectionId}/items

        @type collection_id: string
        @param collection_id: id of collection
        @type bbox: list
        @param bbox: list of minx,miny,maxx,maxy
        @type datetime_: string
        @param datetime_: time extent or time instant
        @type limit: int
        @param limit: limit number of features
        @type offset: int
        @param offset: start position of results
        @type q: string
        @param q: full text search
        @type filter: string
        @param filter: CQL TEXT expression
        @type cql: dict
        @param cql: CQL JSON payload
        @type sortby: tuple
        @param sortby: sort property and direction (`asc`, `desc`)

        @returns: feature results
        """

        return self._request(**self._item_request_args(collection_id, kwargs))

    def _item_request_args(self, collection_id: str, kwargs: dict) -> dict:
        """
        normalize item query parameters into ``_request`` arguments

        Shared by ``collection_items`` and the paginating variants so the
        parameter handling cannot drift between them.

        @type collection_id: string
        @param collection_id: id of collection
        @type kwargs: dict
        @param kwargs: query parameters as passed by the caller

        @returns: ``dict`` of keyword arguments for ``_request``
        """

        kwargs = deepcopy(kwargs)

        if 'bbox' in kwargs:
            kwargs['bbox'] = ','.join(list(map(str, kwargs['bbox'])))
        if 'datetime_' in kwargs:
            kwargs['datetime'] = kwargs.pop('datetime_')
        if 'sortby' in kwargs:
            try:
                sort_property, sort_order = kwargs.pop('sortby')
                if sort_order == 'desc':
                    sortby = f'-{sort_property}'
                else:
                    sortby = sort_property
                kwargs['sortby'] = sortby
            except ValueError as err:
                LOGGER.debug(f'Cannot handle sortby; skipping: {err}')

        if 'cql' in kwargs:
            LOGGER.debug('CQL query detected')
            kwargs2 = deepcopy(kwargs)
            cql = kwargs2.pop('cql')
            path = f'collections/{collection_id}/items?{urlencode(kwargs2)}'
            return {
                'method': 'POST',
                'path': path,
                'data': cql,
                'kwargs': kwargs2
            }

        return {
            'path': f'collections/{collection_id}/items',
            'kwargs': kwargs
        }

    def collection_items_pages(self, collection_id: str,
                               max_pages: int = None, **kwargs: dict):
        """
        implements /collection/{collectionId}/items with paging

        Yields each page of features in turn, following the ``next`` link
        described by OGC API - Features Part 1: Core. Accepts the same
        query parameters as ``collection_items``.

        Prefer this over ``collection_items_all`` for large collections: it
        holds one page in memory at a time, and the caller may stop early.

        @type collection_id: string
        @param collection_id: id of collection
        @type max_pages: int
        @param max_pages: stop after this many pages; ``None`` (default)
                          fetches every page

        @returns: generator of feature collection ``dict`` pages
        """

        yield from self._paginate(
            max_pages=max_pages,
            **self._item_request_args(collection_id, kwargs))

    def collection_items_all(self, collection_id: str, max_pages: int = None,
                             **kwargs: dict) -> dict:
        """
        implements /collection/{collectionId}/items, following all pages

        Convenience wrapper over ``collection_items_pages`` returning a
        single feature collection. Every feature is held in memory, so
        prefer ``collection_items_pages`` for large collections.

        ``numberReturned`` reports the combined feature count. Paging links
        are dropped, since they describe the first page rather than the
        combined result.

        @type collection_id: string
        @param collection_id: id of collection
        @type max_pages: int
        @param max_pages: stop after this many pages; ``None`` (default)
                          fetches every page

        @returns: feature results as a single ``dict``
        """

        result = None
        features = []

        pages = self.collection_items_pages(collection_id,
                                            max_pages=max_pages, **kwargs)

        for page in pages:
            if result is None:
                result = deepcopy(page)
            features.extend(page.get('features') or [])

        if result is None:
            return {}

        result['features'] = features
        result['numberReturned'] = len(features)
        result['links'] = [
            link for link in result.get('links', [])
            if link.get('rel') not in ['next', 'prev', 'previous']
        ]

        return result

    def collection_item(self, collection_id: str, identifier: str) -> dict:
        """
        implements /collections/{collectionId}/items/{featureId}

        @type collection_id: string
        @param collection_id: id of collection
        @type identifier: string
        @param identifier: feature identifier

        @returns: single feature result
        """

        path = f'collections/{collection_id}/items/{identifier}'
        return self._request(path=path)

    def collection_item_create(self, collection_id: str, data: str) -> bool:
        """
        implements POST /collections/{collectionId}/items

        @type collection_id: string
        @param collection_id: id of collection
        @type data: string
        @param data: raw representation of data

        @returns: single feature result
        """

        path = f'collections/{collection_id}/items'

        if isinstance(data, dict):  # JSON
            LOGGER.debug('Detected JSON payload')
            self.headers['Content-Type'] = 'application/geo+json'
        elif data.startswith('<'):  # XML
            data = data.strip()
            LOGGER.debug('Detected XML payload')
            self.headers['Content-Type'] = 'application/xml'

        _ = self._request(method='POST', path=path, data=data)

        return True

    def collection_item_update(self, collection_id: str, identifier: str,
                               data: str) -> bool:
        """
        implements PUT /collections/{collectionId}/items/{featureId}

        @type collection_id: string
        @param collection_id: id of collection
        @type identifier: string
        @param identifier: feature identifier
        @type data: string
        @param data: raw representation of data

        @returns: ``bool`` of update result
        """

        path = f'collections/{collection_id}/items/{identifier}'
        _ = self._request(method='PUT', path=path, data=data)

        return True

    def collection_item_delete(self, collection_id: str, identifier: str) -> bool:
        """
        implements DELETE /collections/{collectionId}/items/{featureId}

        @type collection_id: string
        @param collection_id: id of collection
        @type identifier: string
        @param identifier: feature identifier

        @returns: ``bool`` of deletion result
        """

        path = f'collections/{collection_id}/items/{identifier}'
        _ = self._request(method='DELETE', path=path)

        return True
