       IDENTIFICATION DIVISION.
       PROGRAM-ID. SOLVE.
      * For test_solve.py: decisions on what the statements make of the
      * inputs IN-..., one kind of statement to a paragraph.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-TEXT           PIC X(12).
       01  IN-NUM            PIC 9(5).
       01  IN-SIGNED         PIC S9(5)V99.
       01  IN-PACK           PIC S9(7)V99 COMP-3.
       01  IN-BIN            PIC S9(4) COMP.
       01  IN-DATE           PIC X(8).
       01  IN-AMOUNT         PIC X(10).
       01  IN-PICK           PIC 9.
       01  WS-FLAGS.
           05  WS-NAME-FLAG  PIC X VALUE SPACE.
               88  NAME-OK       VALUE 'Y'.
               88  NAME-BLANK    VALUE 'B'.
               88  NAME-BAD      VALUE 'N'.
           05  WS-NUM-FLAG   PIC X VALUE SPACE.
               88  NUM-OK        VALUE 'Y'.
           05  WS-DATE-FLAG  PIC X VALUE SPACE.
               88  DATE-OK       VALUE 'Y'.
       01  WS-MESSAGE        PIC X(40) VALUE SPACES.
           88  NO-MESSAGE        VALUE SPACES.
       01  WS-TEXT           PIC X(12).
       01  WS-RIGHT          PIC X(6) JUSTIFIED RIGHT.
       01  WS-NUM            PIC 9(7)V99.
       01  WS-SMALL          PIC S9(3).
       01  WS-PACKED         PIC S9(5) COMP-3.
       01  WS-BINARY         PIC S9(9) COMP.
       01  WS-NATIVE         PIC S9(9) COMP-5.
       01  WS-EDITED         PIC -ZZ,ZZ9.99.
       01  WS-EDITED-X REDEFINES WS-EDITED PIC X(10).
       01  WS-DATE-N         PIC 9(8).
       01  WS-DATE-X REDEFINES WS-DATE-N.
           05  WS-YEAR       PIC 9(4).
           05  WS-MONTH      PIC 99.
           05  WS-DAY        PIC 99.
       01  WS-Q              PIC 9(4).
       01  WS-R              PIC 9(4).
       01  WS-I              PIC 9(4) COMP.
       01  WS-COUNT          PIC 9(4) COMP VALUE 0.
       01  WS-TABLE.
           05  WS-ROW OCCURS 5 TIMES.
               10  WS-KEY    PIC X(2).
               10  WS-VALUE  PIC 9(3).
       01  WS-CODE-LIST      PIC X(14) VALUE 'ABACJOSMSUXXZZ'.
       01  WS-CODE-TABLE REDEFINES WS-CODE-LIST.
           05  WS-CODE       PIC X(2) OCCURS 7 TIMES
                             ASCENDING KEY IS WS-CODE INDEXED BY IX-A.
       01  WS-LIMIT-LIST     PIC X(20) VALUE '12340234002000010000'.
       01  WS-LIMIT-TABLE REDEFINES WS-LIMIT-LIST.
           05  WS-LIMIT-ROW OCCURS 5 TIMES DESCENDING KEY IS WS-LIMIT
                            INDEXED BY IX-D IX-E.
               10  WS-LIMIT  PIC 9(4).
       01  WS-PLACE          PIC 9(2) VALUE 0.
       01  WS-WORDS.
           05  WS-WORD-1     PIC X(4) VALUE 'OLD'.
           05  WS-WORD-2     PIC X(4) VALUE 'OLD'.
           05  WS-WORD-3     PIC 9(3) VALUE 7.
           05  WS-WORD-4     PIC S9(3) COMP-3 VALUE 5.
       PROCEDURE DIVISION.
       MAIN-LINE.
           PERFORM CHECK-NAME THRU CHECK-NAME-EXIT
           PERFORM CHECK-NUMBERS
           PERFORM CHECK-DATE THRU CHECK-DATE-EXIT
           PERFORM CHECK-TEXTS
           PERFORM CHECK-TABLE
           PERFORM CHECK-MARKS
           PERFORM CHECK-SEARCH
           PERFORM CHECK-WORDS
           PERFORM OUTER THRU OUTER-EXIT
           EVALUATE TRUE
               WHEN NAME-BLANK
                   MOVE 'NAME?' TO WS-MESSAGE
               WHEN NAME-BAD
                   MOVE 'NAME!' TO WS-MESSAGE
               WHEN NOT NUM-OK
                   MOVE 'NUMBER' TO WS-MESSAGE
               WHEN NOT DATE-OK
                   MOVE 'DATE' TO WS-MESSAGE
               WHEN IN-PICK = 7
                   MOVE 'ALL GOOD, AND SEVEN' TO WS-MESSAGE
               WHEN OTHER
                   CONTINUE
           END-EVALUATE
           GOBACK.

       CHECK-NAME.
           IF IN-TEXT = SPACES OR LOW-VALUES
               SET NAME-BLANK TO TRUE
               GO TO CHECK-NAME-EXIT
           END-IF
           MOVE IN-TEXT TO WS-TEXT
           INSPECT WS-TEXT CONVERTING
               'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
               TO '                                                    '
           IF FUNCTION LENGTH(FUNCTION TRIM(WS-TEXT)) = 0
               SET NAME-OK TO TRUE
           ELSE
               SET NAME-BAD TO TRUE
               GO TO CHECK-NAME-EXIT
           END-IF
           IF FUNCTION UPPER-CASE(IN-TEXT) = 'SMITH'
               ADD 1 TO WS-COUNT
           END-IF.
       CHECK-NAME-EXIT.
           EXIT.

       CHECK-NUMBERS.
           IF IN-NUM IS NUMERIC AND IN-NUM > 0
               SET NUM-OK TO TRUE
           END-IF
           MOVE IN-SIGNED TO WS-NUM
           IF WS-NUM = 123.45
               ADD 1 TO WS-COUNT
           END-IF
           IF IN-SIGNED < -10
               SUBTRACT 1 FROM WS-COUNT GIVING WS-SMALL
               IF WS-SMALL < 0
                   MOVE ZERO TO WS-SMALL
               END-IF
           END-IF
           MOVE IN-PACK TO WS-BINARY WS-PACKED WS-NATIVE
           IF WS-BINARY = 4711
               ADD 1 TO WS-COUNT
           END-IF
           IF WS-PACKED = -42 AND WS-NATIVE = -42
               ADD 1 TO WS-COUNT
           END-IF
           COMPUTE WS-NUM ROUNDED = IN-PACK * 2 + IN-BIN / 4
           IF WS-NUM = 100.25
               ADD 1 TO WS-COUNT
           END-IF
           MOVE IN-BIN TO WS-SMALL
           IF WS-SMALL = 234 AND IN-BIN > 1000
               ADD 1 TO WS-COUNT
           END-IF
           MOVE IN-SIGNED TO WS-EDITED
           IF WS-EDITED-X = '- 1,234.50'
               ADD 1 TO WS-COUNT
           END-IF
           IF FUNCTION TEST-NUMVAL-C(IN-AMOUNT) = 0
               COMPUTE WS-NUM = FUNCTION NUMVAL-C(IN-AMOUNT)
               IF WS-NUM > 500
                   ADD 1 TO WS-COUNT
               END-IF
           END-IF.

       CHECK-DATE.
           IF IN-DATE IS NOT NUMERIC
               GO TO CHECK-DATE-EXIT
           END-IF
           MOVE IN-DATE TO WS-DATE-X
           IF WS-MONTH < 1 OR > 12 OR WS-DAY < 1 OR > 31
               GO TO CHECK-DATE-EXIT
           END-IF
           IF WS-MONTH = 2 AND WS-DAY = 29
               DIVIDE WS-YEAR BY 4 GIVING WS-Q REMAINDER WS-R
               IF WS-R NOT = 0
                   GO TO CHECK-DATE-EXIT
               END-IF
           END-IF
           IF FUNCTION INTEGER-OF-DATE(WS-DATE-N) > 150000
               SET DATE-OK TO TRUE
           END-IF.
       CHECK-DATE-EXIT.
           EXIT.

       CHECK-TEXTS.
           MOVE IN-TEXT TO WS-RIGHT
           IF WS-RIGHT = 'XYZ   '
               ADD 1 TO WS-COUNT
           END-IF
           IF IN-TEXT(3:2) = 'QQ' AND IN-TEXT(1:1) NOT = IN-TEXT(2:1)
               ADD 1 TO WS-COUNT
           END-IF
           IF IN-DATE > 'M' AND IN-DATE < 'MZ'
               ADD 1 TO WS-COUNT
           END-IF
           IF NO-MESSAGE
               STRING 'ID ' IN-NUM ' ' IN-TEXT(1:2) DELIMITED BY SIZE
                   INTO WS-MESSAGE
           END-IF
           IF WS-MESSAGE = 'ID 00042 OK'
               ADD 1 TO WS-COUNT
           END-IF.

       CHECK-TABLE.
           PERFORM VARYING WS-I FROM 1 BY 1 UNTIL WS-I > 5
               MOVE IN-TEXT(WS-I:2) TO WS-KEY(WS-I)
               MOVE WS-I TO WS-VALUE(WS-I)
           END-PERFORM
           IF IN-PICK > 0 AND IN-PICK < 6
               IF WS-KEY(IN-PICK) = 'ZZ' AND WS-VALUE(IN-PICK) = 4
                   ADD 1 TO WS-COUNT
               END-IF
               MOVE 99 TO WS-VALUE(IN-PICK)
           END-IF
           PERFORM VARYING WS-I FROM 1 BY 1 UNTIL WS-I > 5
                   OR WS-VALUE(WS-I) = 99
               CONTINUE
           END-PERFORM
           IF WS-I = 3
               ADD 1 TO WS-COUNT
           END-IF.

       CHECK-MARKS.
           MOVE IN-TEXT TO WS-TEXT
           MOVE 0 TO WS-I
           INSPECT WS-TEXT TALLYING WS-I FOR ALL 'S' ALL 'U'
           IF WS-I = 3
               ADD 1 TO WS-COUNT
           END-IF
           INSPECT WS-TEXT REPLACING LEADING 'Z' BY '0' ALL ' ' BY '-'
           IF WS-TEXT = '000A--------'
               ADD 1 TO WS-COUNT
           END-IF.

       CHECK-SEARCH.
           SEARCH ALL WS-CODE
               AT END
                   SET IX-A TO 1
               WHEN WS-CODE(IX-A) = IN-TEXT(1:2)
                   ADD 1 TO WS-COUNT
           END-SEARCH
           IF IX-A = 5
               ADD 1 TO WS-COUNT
           END-IF
           SEARCH ALL WS-LIMIT-ROW
               AT END
                   MOVE 1 TO WS-COUNT
               WHEN WS-LIMIT(IX-D) = IN-BIN
                   ADD 1 TO WS-COUNT
           END-SEARCH
           SET IX-D TO IN-PICK
           IF IX-D > 0
               SEARCH WS-LIMIT-ROW VARYING WS-PLACE
                   AT END
                       MOVE 99 TO WS-PLACE
                   WHEN WS-LIMIT(IX-D) < IN-BIN
                       ADD 1 TO WS-COUNT
                   WHEN WS-LIMIT(IX-D) = 20 AND IN-PICK = 3
                       MOVE 77 TO WS-PLACE
               END-SEARCH
           END-IF
           IF WS-PLACE = 77
               ADD 1 TO WS-COUNT
           END-IF
           SET IX-E TO 4
           SEARCH WS-LIMIT-ROW VARYING IX-E
               WHEN WS-LIMIT(IX-E) = IN-NUM
                   ADD 1 TO WS-COUNT
           END-SEARCH.

       CHECK-WORDS.
           IF IN-PICK > 1
               UNSTRING IN-TEXT(1:IN-PICK) DELIMITED BY ' '
                   INTO WS-WORD-1 WS-WORD-2
               END-UNSTRING
           END-IF
           IF WS-WORD-1 = 'ab' AND WS-WORD-2 = 'cd'
               ADD 1 TO WS-COUNT
           END-IF
           IF IN-PICK = 4
               INITIALIZE WS-WORDS REPLACING NUMERIC DATA BY 3
           END-IF
           IF IN-PICK = 5
               INITIALIZE WS-WORDS REPLACING ALPHANUMERIC DATA BY 'N'
                   THEN TO DEFAULT
           END-IF
           IF WS-WORD-3 = 3 AND WS-WORD-4 = 3 AND WS-WORD-1 NOT = 'N'
               ADD 1 TO WS-COUNT
           END-IF
           IF WS-WORD-1 = 'N' AND WS-WORD-3 = 0
               ADD 1 TO WS-COUNT
           END-IF.

       OUTER.
           PERFORM INNER THRU INNER-EXIT
           IF IN-PICK = 8
               ADD 1 TO WS-COUNT
           END-IF.
       OUTER-EXIT.
           EXIT.
       INNER.
           IF IN-PICK = 9
               GO TO OUTER-EXIT
           END-IF
           IF IN-PICK = 9
               ADD 1 TO WS-COUNT
           END-IF.
       INNER-EXIT.
           EXIT.
