/// Serves the shop over HTTP.

import Collections
import Store

/// Serves the store until it stops.
public func serve(store: Store) -> Bool {
    helper()
    return true
}

/// One page of the shop.
public struct Page {
    public let title: String
    public var hits = 0
    public var label: String { title }
}

func helper() {}
