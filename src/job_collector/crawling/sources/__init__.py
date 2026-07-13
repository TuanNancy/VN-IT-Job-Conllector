from job_collector.crawling.sources.itviec import ITviecSource
from job_collector.crawling.sources.topcv import TopCVSource
from job_collector.crawling.sources.vietnamworks import VietnamWorksSource

SOURCES = {
    "itviec": ITviecSource(),
    "topcv": TopCVSource(),
    "vietnamworks": VietnamWorksSource(),
}
