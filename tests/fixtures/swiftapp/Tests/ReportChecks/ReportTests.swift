import XCTest
@testable import Report

final class ReportTests: XCTestCase {
    func testTally() {
        XCTAssertEqual(tally(), 0)
    }
}
