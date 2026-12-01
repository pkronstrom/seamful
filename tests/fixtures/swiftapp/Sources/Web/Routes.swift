import Report
import Store

/// The page for a path.
public func route(_ path: String) async throws -> Page {
    let items: [Item] = weekly(Store(path: path))
    return Page(title: "\(items.count)")
}
