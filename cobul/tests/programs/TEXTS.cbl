      * Texts in fixed places compared with constants: shorter, longer,
      * a group, a part of an item, an element of a table, the constant
      * first, and what is not such a test.
       IDENTIFICATION DIVISION.
       PROGRAM-ID. TEXTS.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-KEY PIC X(12).
       01 W-KEYS REDEFINES W-KEY.
          05 W-KIND PIC X(4).
          05 W-PART PIC X(2) OCCURS 3.
          05 W-NUM  PIC 9(2).
       01 W-EDGE PIC X(4) JUSTIFIED RIGHT.
       PROCEDURE DIVISION.
       MAIN-P.
           ACCEPT W-KEY.
           MOVE W-PART (2) TO W-EDGE.
           EVALUATE W-KIND
             WHEN 'A'      DISPLAY 'A'
             WHEN 'AB  '   DISPLAY 'AB'
             WHEN 'ABCDE'  DISPLAY 'ABCDE'
             WHEN 'ABCD  ' DISPLAY 'ABCD'
             WHEN SPACES   DISPLAY 'SPACES'
           END-EVALUATE.
           IF W-KEY (2:3) = 'BC' DISPLAY 'BC'.
           IF 'EF' NOT = W-PART (2) DISPLAY 'EF'.
           IF W-KEYS = 'ABCDEF' DISPLAY 'GROUP'.
           IF W-NUM = '07' DISPLAY 'SEVEN'.
           IF W-NUM = 8 DISPLAY 'EIGHT'.
           IF W-EDGE = '  EF' DISPLAY 'EDGE'.
           IF W-KIND < 'B' DISPLAY 'LESS'.
           IF W-KIND = ALL 'A' DISPLAY 'ALL A'.
           STOP RUN.
