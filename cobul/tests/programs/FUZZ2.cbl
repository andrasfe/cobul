       IDENTIFICATION DIVISION.
       PROGRAM-ID. FUZZ2.
      * For the paragraph fuzzer (cobul/parafuzz.py): values a paragraph
      * compares after it copied them, a value put together from two
      * items, a condition of many parts, and a function of an item.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  IN-SSN           PIC X(3) VALUE SPACES.
       01  IN-STATE         PIC XX VALUE 'ZZ'.
       01  IN-ZIP           PIC X(5) VALUE '00000'.
       01  IN-NAME          PIC X(10) VALUE SPACES.
       01  WS-WORK.
           05  WS-PART      PIC X(3).
           05  WS-PART-N REDEFINES WS-PART PIC 9(3).
               88  BAD-PART VALUES 0, 666, 900 THRU 999.
       01  WS-COMBO         PIC X(4).
           88  GOOD-COMBO   VALUES 'AK99', 'AL35', 'AL36', 'AZ85'.
       01  WS-NEW.
           05  NEW-01       PIC X(4) VALUE 'N01'.
           05  NEW-02       PIC X(4) VALUE 'N02'.
           05  NEW-03       PIC X(4) VALUE 'N03'.
           05  NEW-04       PIC X(4) VALUE 'N04'.
           05  NEW-05       PIC X(4) VALUE 'N05'.
           05  NEW-06       PIC X(4) VALUE 'N06'.
           05  NEW-07       PIC X(4) VALUE 'N07'.
           05  NEW-08       PIC X(4) VALUE 'N08'.
           05  NEW-09       PIC X(4) VALUE 'N09'.
           05  NEW-10       PIC X(4) VALUE 'N10'.
           05  NEW-11       PIC X(4) VALUE 'N11'.
           05  NEW-12       PIC X(4) VALUE 'N12'.
       01  WS-OLD.
           05  OLD-01       PIC X(4) VALUE 'O01'.
           05  OLD-02       PIC X(4) VALUE 'O02'.
           05  OLD-03       PIC X(4) VALUE 'O03'.
           05  OLD-04       PIC X(4) VALUE 'O04'.
           05  OLD-05       PIC X(4) VALUE 'O05'.
           05  OLD-06       PIC X(4) VALUE 'O06'.
           05  OLD-07       PIC X(4) VALUE 'O07'.
           05  OLD-08       PIC X(4) VALUE 'O08'.
           05  OLD-09       PIC X(4) VALUE 'O09'.
           05  OLD-10       PIC X(4) VALUE 'O10'.
           05  OLD-11       PIC X(4) VALUE 'O11'.
           05  OLD-12       PIC X(4) VALUE 'O12'.
       01  WS-RESULT        PIC X(12) VALUE SPACES.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM COPY-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM JOIN-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM SAME-PARA
           DISPLAY 'RESULT=' WS-RESULT
           PERFORM NAME-PARA
           DISPLAY 'RESULT=' WS-RESULT
           STOP RUN.
       COPY-PARA.
           MOVE 'NOT-NUMBER' TO WS-RESULT
           MOVE IN-SSN TO WS-PART
           IF WS-PART IS NUMERIC
               IF BAD-PART
                   MOVE 'BAD' TO WS-RESULT
               ELSE
                   MOVE 'GOOD' TO WS-RESULT
               END-IF
           END-IF.
       JOIN-PARA.
           STRING IN-STATE IN-ZIP (1:2) DELIMITED BY SIZE
               INTO WS-COMBO
           IF GOOD-COMBO
               MOVE 'COMBO' TO WS-RESULT
           ELSE
               MOVE 'NO-COMBO' TO WS-RESULT
           END-IF.
       SAME-PARA.
           IF  NEW-01 = OLD-01
           AND NEW-02 = OLD-02
           AND NEW-03 = OLD-03
           AND NEW-04 = OLD-04
           AND NEW-05 = OLD-05
           AND NEW-06 = OLD-06
           AND NEW-07 = OLD-07
           AND NEW-08 = OLD-08
           AND NEW-09 = OLD-09
           AND NEW-10 = OLD-10
           AND NEW-11 = OLD-11
           AND NEW-12 = OLD-12
               MOVE 'SAME' TO WS-RESULT
           ELSE
               MOVE 'CHANGED' TO WS-RESULT
           END-IF.
       NAME-PARA.
           IF FUNCTION UPPER-CASE (FUNCTION TRIM (IN-NAME)) = 'ADA'
               MOVE 'ADA' TO WS-RESULT
           ELSE
               MOVE 'NOT-ADA' TO WS-RESULT
           END-IF.
