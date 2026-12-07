# Trains from Oslo S that stop at Nittedal (RE30 and R31), from Entur's journey planner.
#
# Used as an overlay in config.nu, and run as a script without the config by the
# fish function and the tuios popup (tuios/scripts/nittedal.sh).

const QUERY = "
query GetDepartures($stopPlace: String!, $lines: [ID!]!, $numberOfDepartures: Int, $startTime: DateTime) {
  stopPlace(id: $stopPlace) {
    estimatedCalls(timeRange: 86400, numberOfDepartures: $numberOfDepartures, startTime: $startTime, whiteListed: {lines: $lines}) {
      aimedDepartureTime
      expectedDepartureTime
      cancellation
      situations { summary { language value } }
      serviceJourney { journeyPattern { quays { name } } line { publicCode } }
      destinationDisplay { frontText }
      quay { publicCode }
    }
  }
}
"

def start-time [at?: string] {
    let now = date now
    if $at != null and ($at =~ '^\d{1,2}:\d{2}$') {
        let hm = $at | split row ":" | each { into int }
        $"($now | format date '%Y-%m-%d')T($hm.0 | fill -a r -w 2 -c '0'):($hm.1 | fill -a r -w 2 -c '0')($now | format date '%z')"
    } else {
        $now | format date "%Y-%m-%dT%H:%M%z"
    }
}

# Departures as records: time, delay (minutes), destination, line, quay, cancelled, situation.
export def departures [count: int = 5, at?: string] {
    let body = {
        query: $QUERY
        variables: {
            stopPlace: "NSR:StopPlace:59872"
            lines: ["VYG:Line:RE30", "VYG:Line:R31"]
            numberOfDepartures: $count
            startTime: (start-time $at)
        }
    }
    http post --content-type application/json --headers {"ET-Client-Name": "dotfiles-nittedal-cli"} https://api.entur.io/journey-planner/v3/graphql $body
    | get data.stopPlace.estimatedCalls
    | where {|call| $call.serviceJourney.journeyPattern.quays | any {|q| $q.name == "Nittedal stasjon" } }
    | each {|call|
        let expected = $call.expectedDepartureTime | into datetime
        let aimed = $call.aimedDepartureTime | into datetime
        let situations = $call.situations | each {|s|
            $s.summary | where language == "no" | append $s.summary | get -o 0.value
        } | compact | uniq
        {
            time: ($expected | format date "%H:%M")
            delay: (($expected - $aimed) / 1min | math round)
            destination: $call.destinationDisplay.frontText
            line: $call.serviceJourney.line.publicCode
            quay: $call.quay.publicCode
            cancelled: $call.cancellation
            situation: ($situations | str join "; ")
        }
    }
    | sort-by time
}

# Show the next departures from Oslo S that stop at Nittedal.
export def main [
    count?: int    # how many departures (default 5)
    at?: string    # start at HH:MM today instead of now
    --json         # print JSON records instead of a table
] {
    let rows = departures ($count | default 5) $at
    if $json { return ($rows | to json -r) }
    let unused = ["delay" "cancelled" "situation"] | where {|col|
        $rows | get $col | all {|v| $v in [0 false ""] }
    }
    $rows | reject ...$unused | table -i false
}
