/// The weekly report.

import Store

enum ReportError: Error { case a, b }

/// What sold this week.
public func weekly(_ store: Store) -> [Item] {
    do {
        try check()
    } catch ReportError.a, ReportError.b {
        return []
    } catch {
        return []
    }
    return []
}

func check() throws {}

func tally() -> Int { 0 }
