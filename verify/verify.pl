#!/usr/bin/perl
# Independent checker for LawReplay 0.1, written from SPEC.md only:
# section 3 (canonical text, words), 4 (prints), 5 (replay, what a log may hold),
# section 7 checks 4 and 5, and the sum in check 1.
#   perl verify.pl                  vectors, then every act under corpus/
#   perl verify.pl <act folder>...  those acts only
use strict;
use warnings;
use feature 'unicode_strings';
use Encode qw(decode encode);
use Digest::SHA qw(sha256_hex);
use JSON::PP ();
use Unicode::Normalize qw(NFC NFKD);

binmode STDOUT, ':encoding(UTF-8)';

# ---- section 3
my $WS = qr/[\x{9}-\x{D}\x{20}\x{85}\x{A0}\x{1680}\x{2000}-\x{200A}\x{2028}\x{2029}\x{202F}\x{205F}\x{3000}]/;

sub line_of {
    my ($s) = @_;
    $s =~ s/[\x{AD}\x{200B}\x{2060}\x{FEFF}]//g;
    $s = NFC($s);
    $s =~ s/$WS+/ /g;
    $s =~ s/\A | \z//g;
    return $s;
}

sub words {
    my ($s) = @_;
    $s = NFKD(lc(NFKD($s)));
    $s =~ s/[\x{300}-\x{36F}]//g;
    $s =~ s/\x{3C2}/\x{3C3}/g;
    $s =~ s/[^\p{L}\p{N}\p{M}]//g;
    return $s;
}

# ---- section 4
sub print_of { join "\n", grep { defined && length } @{ $_[0] }{qw(num heading text)} }
sub day_of   { $_[0]{from} // $_[0]{seen} }

# ---- section 5.1: apply one statement to the order of names and to what is known of each
sub placed {    # the order after moving or inserting $at; undef if `after` is not there
    my ($order, $known, $at, $after) = @_;
    return [ $known ? @$order : (@$order, $at) ] unless defined $after;
    my @o = $known ? (grep { $_ ne $at } @$order) : @$order;
    return [ $at, @o ] if $after eq '^';
    my ($i) = grep { $o[$_] eq $after } 0 .. $#o;
    return undef unless defined $i;
    splice @o, $i + 1, 0, $at;
    return \@o;
}

sub apply_st {
    my ($state, $st) = @_;
    my ($at, $after) = @$st{qw(at after)};
    my $known = exists $state->{last}{$at};
    if (!$known || defined $after) {
        my $new = placed($state->{order}, $known, $at, $after)
            // die "statement on $at stands after '$after', which is not there\n";
        $state->{order} = $new;
    }
    $state->{last}{$at} = $st;
}

sub in_force { grep { !$_->{gone} } map { $_[0]{last}{$_} } @{ $_[0]{order} } }

sub replay {
    my ($log, $day) = @_;
    my $state = { order => [], last => {} };
    apply_st($state, $_) for grep { day_of($_) le $day } @$log;
    return $state;
}

# what each statement adds to the two strings of section 4, worked out once
sub part {
    my ($cache, $st) = @_;
    return @{ $cache->{$st} //= do {
        my $p = print_of($st);
        [ encode('UTF-8', words($p)), encode('UTF-8', "$st->{at}\t" . sha256_hex(encode('UTF-8', $p)) . "\n") ];
    } };
}

sub row {
    my ($cache, $state, $day) = @_;
    my (@w, @e);
    for my $st (in_force($state)) { my ($w, $e) = part($cache, $st); push @w, $w; push @e, $e }
    return { day => $day, provisions => scalar @w, words => sha256_hex(join '', @w), exact => sha256_hex(join '', @e) };
}

sub rows {
    my ($log) = @_;
    my %cache;    # keyed by statement: lives as long as this log
    my %days = map { day_of($_) => 1 } @$log;
    my @days = sort keys %days;
    my $sorted = !grep { day_of($log->[$_]) lt day_of($log->[ $_ - 1 ]) } 1 .. $#$log;
    return map { row(\%cache, replay($log, $_), $_) } @days unless $sorted;
    my $state = { order => [], last => {} };
    my ($i, @rows) = 0;
    for my $day (@days) {
        apply_st($state, $log->[ $i++ ]) while $i < @$log && day_of($log->[$i]) eq $day;
        push @rows, row(\%cache, $state, $day);
    }
    return @rows;
}

sub tsv_of {
    return join '', map { join("\t", @$_) . "\n" }
        [qw(day provisions words exact)], map { [ @$_{qw(day provisions words exact)} ] } @_;
}

# ---- section 7, check 4: what section 2, 3 and 5 forbid
my @KEYS = qw(at from seen num heading text gone after scope by published src);
my %KNOWN = map { $_ => 1 } @KEYS;
my %SHORT = ('"' => '\"', '\\' => '\\\\', "\n" => '\n', "\r" => '\r', "\t" => '\t', "\b" => '\b', "\f" => '\f');

sub js {
    my ($v) = @_;
    return $v ? 'true' : 'false' if JSON::PP::is_bool($v);
    return '[' . join(',', map { js($_) } @$v) . ']' if ref $v eq 'ARRAY';
    return 'null' unless defined $v;
    (my $s = $v) =~ s/(["\\\x00-\x1F])/$SHORT{$1} \/\/ sprintf('\u%04x', ord $1)/ge;
    return qq("$s");
}

sub is_date {
    my ($d) = @_;
    return 0 unless $d =~ /\A([0-9]{4})-([0-9]{2})-([0-9]{2})\z/;
    my ($y, $m, $dd) = ($1, $2, $3);
    return 0 if $m < 1 || $m > 12 || $dd < 1;
    my @len = (31, ($y % 4 == 0 && $y % 100 != 0 || $y % 400 == 0) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31);
    return $dd <= $len[$m - 1];
}

# one statement taken by itself; $raw is its line, when there is one
sub check_statement {
    my ($st, $raw, $sources) = @_;
    my @bad;
    push @bad, "unknown key $_" for grep { !$KNOWN{$_} } sort keys %$st;
    for my $k (grep { exists $st->{$_} } @KEYS) {
        my $v = $st->{$k};
        if (!defined $v || (ref $v eq 'ARRAY' ? !@$v : !ref $v && $v eq '')) { push @bad, "empty value: $k" }
        elsif ($k eq 'gone') { push @bad, 'gone is not true' unless JSON::PP::is_bool($v) && $v }
        elsif ($k eq 'by')   { push @bad, 'by is not a list of names' unless ref $v eq 'ARRAY' && !grep { !defined || ref || $_ eq '' } @$v }
        elsif (ref $v)       { push @bad, "$k is not a string" }
    }
    return @bad if grep { /not a |empty value/ } @bad;    # the rest needs well formed values
    if (defined $raw && !grep { /unknown key/ } @bad) {
        my $again = '{' . join(',', map { js($_) . ':' . js($st->{$_}) } grep { exists $st->{$_} } @KEYS) . '}';
        push @bad, 'key order, spacing or escaping' unless $again eq $raw;
    }
    push @bad, 'no at' unless exists $st->{at};
    push @bad, 'not a provision name' if exists $st->{at} && $st->{at} !~ /\A[\p{L}\p{N}][\p{L}\p{N}._\-]*\z/;
    push @bad, 'both from and seen' if exists $st->{from} && exists $st->{seen};
    push @bad, 'neither from nor seen' unless exists $st->{from} || exists $st->{seen};
    for my $k (qw(from seen published)) {
        push @bad, "$k is not a day that exists" if exists $st->{$k} && !is_date($st->{$k});
    }
    for my $k (qw(num heading)) {
        push @bad, "$k is not canonical" if exists $st->{$k} && line_of($st->{$k}) ne $st->{$k};
    }
    push @bad, 'text is not canonical'
        if exists $st->{text} && grep { $_ eq '' || line_of($_) ne $_ } split /\n/, $st->{text}, -1;
    push @bad, 'gone, with a text' if $st->{gone} && exists $st->{text};
    push @bad, 'by is not sorted' if $st->{by} && "@{ $st->{by} }" ne join(' ', sort @{ $st->{by} });
    if (!exists $st->{src}) { push @bad, 'no src' }
    elsif ($st->{src} !~ /\A[0-9a-f]{16}\z/) { push @bad, 'src is not 16 hex digits' }
    elsif ($sources && !$sources->{ $st->{src} }) { push @bad, 'src is not in sources.jsonl' }
    return @bad;
}

# the whole log: each statement by itself and against the lines before it
sub check_log {
    my ($log, $raws, $sources) = @_;
    my (@bad, %twice, $prev);
    my $state = { order => [], last => {} };
    for my $n (0 .. $#$log) {
        my $st = $log->[$n];
        my @why = check_statement($st, $raws && $raws->[$n], $sources);
        my $day = day_of($st);
        if (defined $st->{at} && !ref $st->{at} && defined $day && !ref $day) {
            my ($at, $after) = @$st{qw(at after)};
            push @why, 'two statements on one provision for one day' if $twice{"$at\t$day"}++;
            push @why, 'not sorted by day' if defined $prev && $day lt $prev;
            $prev = $day;
            my $old = $state->{last}{$at};
            my $moves = 0;
            if (defined $after && $after ne '') {
                if ($after eq $at) { push @why, 'after names itself' }
                elsif ($after ne '^' && !$state->{last}{$after}) { push @why, 'after names a provision no earlier line brought in' }
                else {
                    my $without = placed($state->{order}, !!$old, $at, undef);
                    my $with    = placed($state->{order}, !!$old, $at, $after);
                    $moves = "@$with" ne "@$without";
                    push @why, 'after moves nothing' unless $moves;
                }
            }
            if ($old) {
                push @why, 'changes nothing'
                    if !$moves && !defined $after && print_of($st) eq print_of($old) && !$st->{gone} == !$old->{gone};
            }
            elsif (!$st->{gone} && print_of($st) eq '') { push @why, 'says nothing: new, no print, not gone' }
            # carry on, without an `after` that cannot be followed
            my $lost = defined $after && ($after eq $at || ($after ne '^' && !$state->{last}{$after}));
            apply_st($state, $lost ? { %$st, after => undef } : $st);
        }
        push @bad, map { "line " . ($n + 1) . ": $_" } @why;
    }
    return @bad;
}

# ---- files
sub slurp {
    my ($path) = @_;
    open my $f, '<:raw', $path or die "$path: $!\n";
    local $/;
    return scalar <$f>;
}
sub lines_of {    # UTF-8, every line ends with \n
    my ($path, $bad) = @_;
    my $text = decode('UTF-8', slurp($path), Encode::FB_CROAK());
    push @$bad, "check 4: $path: \\r or no final \\n" if $text =~ /\r/ || $text !~ /\n\z/;
    return split /\n/, $text;
}
my $J = JSON::PP->new;

sub check_act {
    my ($dir) = @_;
    my (@bad, %sources);
    for my $src (map { $J->decode($_) } lines_of("$dir/sources.jsonl", \@bad)) {
        $sources{ substr($src->{sha256}, 0, 16) } = 1;
        my $sum = $src->{kept};
        $sum += $_ for values %{ $src->{left} };
        push @bad, "check 1: $src->{url}: $sum letters accounted for, $src->{letters} in the document" if $sum != $src->{letters};
    }
    my @raw = lines_of("$dir/log.jsonl", \@bad);
    my @log = map { $J->decode($_) } @raw;
    push @bad, map { "check 4: $_" } check_log(\@log, \@raw, \%sources);
    my @rows = rows(\@log);
    my $got  = encode('UTF-8', tsv_of(@rows));
    my $want = slurp("$dir/prints.tsv");
    if ($got ne $want) {
        my @g = split /\n/, $got;
        my @w = split /\n/, $want;
        my ($i) = grep { ($g[$_] // '') ne ($w[$_] // '') } 0 .. (@g > @w ? $#g : $#w);
        push @bad, 'check 5: prints.tsv differs' . (defined $i ? " first at line " . ($i + 1) : ' (bytes)');
    }
    return (scalar @rows, scalar @log, $got eq $want, @bad);
}

sub run_vectors {
    my $u = JSON::PP->new->utf8;
    my $fails = 0;
    my $text = $u->decode(slurp('vectors/text.json'));
    my $ok = 0;
    for my $c (@$text) {
        if (line_of($c->{in}) eq $c->{line} && words($c->{in}) eq $c->{words}) { $ok++ }
        else { print "FAIL text '$c->{case}'\n"; $fails++ }
    }
    printf "text: %d/%d\n", $ok, scalar @$text;

    my $r = $u->decode(slurp('vectors/replay.json'));
    my ($s, $p) = (0, 0);
    for my $want (@{ $r->{states} }) {
        my @got = map { $_->{at} } in_force(replay($r->{log}, $want->{day}));
        if ("@got" eq "@{ $want->{provisions} }") { $s++ } else { print "FAIL state $want->{day}: @got\n"; $fails++ }
    }
    my @rows = rows($r->{log});
    for my $i (0 .. $#{ $r->{prints} }) {
        my ($want, $got) = ($r->{prints}[$i], $rows[$i] // {});
        my @wrong = grep { ($got->{$_} // '') ne $want->{$_} } qw(day provisions words exact);
        if (@wrong) { print "FAIL prints $want->{day}: @wrong\n"; $fails++ } else { $p++ }
    }
    printf "replay: states %d/%d, prints %d/%d (rows from the log: %d)\n",
        $s, scalar @{ $r->{states} }, $p, scalar @{ $r->{prints} }, scalar @rows;
    $fails++ if @rows != @{ $r->{prints} };
    # not asked by section 8, but the log of replay.json should be one a checker accepts
    my @bad = check_log($u->decode(slurp('vectors/replay.json'))->{log}, undef, undef);
    print 'replay log under check 4: ', (@bad ? "REFUSED @bad" : 'accepted'), "\n";

    my $refuse = $u->decode(slurp('vectors/refuse.json'));
    my $no = 0;
    for my $c (@$refuse) {
        my @why = check_log($c->{log}, undef, undef);    # parsed objects: no line, no sources.jsonl
        if (@why) { $no++; print "  refused '$c->{case}' -> ", join('; ', @why), "\n" }
        else      { print "FAIL not refused: '$c->{case}'\n"; $fails++ }
    }
    printf "refuse: %d/%d refused\n", $no, scalar @$refuse;
    return $fails;
}

my @acts  = @ARGV ? @ARGV : sort glob('corpus/*/*');
my $fails = @ARGV ? 0 : run_vectors();
my ($good, $same, $all_rows, $all_statements) = (0, 0, 0, 0);
for my $dir (@acts) {
    my ($rows, $statements, $equal, @bad) = check_act($dir);
    $all_rows += $rows;
    $all_statements += $statements;
    $same++ if $equal;
    $good++ unless @bad;
    $fails++ if @bad;
    printf "%-4s %-42s %4d statements %3d rows prints.tsv %s\n",
        @bad ? 'FAIL' : 'ok', $dir, $statements, $rows, $equal ? 'identical' : 'DIFFERS';
    print "     $_\n" for @bad > 6 ? (@bad[0 .. 4], '... ' . (@bad - 5) . ' more') : @bad;
}
printf "acts: %d/%d ok, %d/%d identical prints.tsv, %d rows, %d statements\n",
    $good, scalar @acts, $same, scalar @acts, $all_rows, $all_statements;
exit($fails ? 1 : 0);
